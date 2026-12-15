# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Applies changes of the merged graph (app.graph.state) and re-derives the buildings they touch.

What a building is, from the booking point of view:

* an IBPDI building with every IFC tree linked to it (IBPDI building -> IfcBuilding), the
  uploaded model as well as storeys and spaces created by hand. On the gaeco test instance
  "ekkodale Headquarter" has three such trees, only one of them with geometry;
* or an IfcBuilding no IBPDI building links to.

Below it: storeys (aggregates), spaces (aggregates from a storey) and desks - furniture contained
in a storey or a space whose name or object type says it is a desk. A space directly under a
building has no storey and is left out (the booking tables need one), as in the ESG aggregator.

Every change re-derives the affected buildings completely from the stored nodes and edges, so
applying a change twice, or reading a topic again, gives the same rows.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import Settings, settings
from ..models.building import Building
from ..models.desk import Desk
from ..models.level import Level
from ..models.room import Room
from ..services.space_rules import apply_rules
from .geometry import link_geometry
from .ifc_models import READY, WAITING
from .models import GraphNode, GraphRelation, IfcModel

logger = logging.getLogger(__name__)

IBPDI_BUILDING = "ibpdi_building"
ADDRESS = "address"
PROJECT = "project"
SITE = "site"
BUILDING = "building"
STOREY = "storey"
SPACE = "space"
FURNITURE = "furniture"


class Vocabulary:
    """The configured identifiers, normalised for matching (full identifier, case-insensitive)."""

    def __init__(self, config: Settings):
        self.kinds = {
            config.class_ibpdi_building.lower(): IBPDI_BUILDING,
            config.class_ibpdi_address.lower(): ADDRESS,
            config.class_ifc_project.lower(): PROJECT,
            config.class_ifc_site.lower(): SITE,
            config.class_ifc_building.lower(): BUILDING,
            config.class_ifc_storey.lower(): STOREY,
        }
        # Subclasses per predefined type (IfcSpaceINTERNAL, IfcFurnitureDESK) count as well.
        self.prefix_kinds = {
            config.class_ifc_space.lower(): SPACE,
            config.class_ifc_furniture.lower(): FURNITURE,
        }
        self.aggregates = config.relation_aggregates.lower()
        self.contains = config.relation_contains.lower()
        self.links = config.building_link_relations
        self.address = config.relation_address.lower()
        self.predicates = self.links | {self.aggregates, self.contains, self.address}
        self.name = [p.lower() for p in config._list(config.props_name)]
        self.long_name = [p.lower() for p in config._list(config.props_long_name)]
        self.global_id = [p.lower() for p in config._list(config.props_global_id)]
        self.object_type = [p.lower() for p in config._list(config.props_object_type)]
        self.area = [p.lower() for p in config._list(config.props_area)]
        self.desk = re.compile(config.desk_pattern, re.IGNORECASE)
        self.latitude = [p.lower() for p in config._list(config.address_latitude)]
        self.longitude = [p.lower() for p in config._list(config.address_longitude)]
        self.street = [p.lower() for p in config._list(config.address_street)]
        self.house_number = [p.lower() for p in config._list(config.address_house_number)]
        self.postal_code = [p.lower() for p in config._list(config.address_postal_code)]
        self.city = [p.lower() for p in config._list(config.address_city)]

    def kind(self, classification: str | None) -> str | None:
        if not classification:
            return None
        c = classification.lower()
        if c in self.kinds:
            return self.kinds[c]
        for prefix, kind in self.prefix_kinds.items():
            # A predefined type is upper case (IfcSpaceINTERNAL); IfcSpaceHeater and
            # IfcSpaceHeaterRADIATOR are other classes that only share the prefix.
            rest = classification[len(prefix) :]
            if c.startswith(prefix) and (not rest or rest.isupper()):
                return kind
        return None


def _first(properties: dict, uris: Iterable[str]) -> str | None:
    for uri in uris:
        value = properties.get(uri)
        if value is not None and str(value).strip():
            return str(value).strip()
    return None


def _by_name(properties: dict, names: Iterable[str]) -> str | None:
    """First filled property whose identifier ends in one of the names (case-insensitive)."""
    for name in names:
        for uri, value in properties.items():
            last = re.split(r"[/#]", uri)[-1]
            if last == name and value is not None and str(value).strip():
                return str(value).strip()
    return None


def _coordinate(value: str | None, limit: float) -> float | None:
    try:
        number = float(str(value).replace(",", "."))
    except (TypeError, ValueError):
        return None
    return number if -limit <= number <= limit and number != 0 else None


def _number(value: str | None) -> float | None:
    """Parses '21.5', '18,25' or '21.5 m2'; anything else (or negative) is no value."""
    if not value:
        return None
    match = re.match(r"^\s*(-?[\d.,]+)", value)
    if not match:
        return None
    text = match.group(1)
    if "," in text and "." in text:
        decimal = "," if text.rfind(",") > text.rfind(".") else "."
        text = text.replace("." if decimal == "," else ",", "").replace(",", ".")
    else:
        text = text.replace(",", ".")
    try:
        number = float(text)
    except ValueError:
        return None
    return number if number >= 0 else None


_STOREY_WORDS = {"eg": 0, "erdgeschoss": 0, "ug": -1, "kg": -1, "untergeschoss": -1}


def storey_ordinal(name: str | None) -> int | None:
    """'Ebene -1' -> -1, 'OG 2' -> 2, 'EG' -> 0, 'UG' -> -1; None when the name says nothing."""
    if not name:
        return None
    lowered = name.strip().lower()
    match = re.search(r"-?\d+", lowered)
    if match:
        number = int(match.group())
        if re.search(r"\b(ug|kg|untergeschoss)\b", lowered) and number > 0:
            return -number
        return number
    for word, ordinal in _STOREY_WORDS.items():
        if re.search(rf"\b{word}\b", lowered):
            return ordinal
    return None


def desk_display_name(name: str | None, object_type: str | None, global_id: str | None) -> str:
    """Revit names look like 'Tisch 1200x800:Tisch 1200x800:2404339' - shown as 'Tisch 1200x800
    #2404339'."""
    source = name or object_type or ""
    parts = [p.strip() for p in source.split(":") if p.strip()]
    if len(parts) >= 2:
        return f"{parts[0]} #{parts[-1]}"
    if parts:
        return parts[0]
    return f"Tisch {global_id}" if global_id else "Tisch"


@dataclass(frozen=True)
class NodeUpserted:
    """A node of the merged graph, in full: its values from every use case that shows it."""

    id: str
    classification: str
    properties: dict[str, str | None]
    use_case_id: str = ""


@dataclass(frozen=True)
class NodeDeleted:
    """No use case shows the node active any more."""

    id: str


@dataclass(frozen=True)
class RelationChanged:
    subject: str
    predicate: str
    object: str
    deleted: bool = False


Change = NodeUpserted | NodeDeleted | RelationChanged

#: How many ids one statement names at most.
_BLOCK = 500


def _blocks(ids: Iterable[str]) -> Iterable[list[str]]:
    items = list(ids)
    for start in range(0, len(items), _BLOCK):
        yield items[start : start + _BLOCK]


@dataclass
class _Tree:
    """Everything below one bookable building, read from the projection."""

    storeys: list[GraphNode] = field(default_factory=list)
    spaces: dict[str, list[GraphNode]] = field(default_factory=dict)  # storey id -> spaces
    desks: dict[str, list[GraphNode]] = field(default_factory=dict)  # storey id -> desks
    desk_space: dict[str, str] = field(default_factory=dict)  # desk id -> containing space id
    names: list[str] = field(default_factory=list)  # names of the IfcBuildings, as fallback


class GraphProjector:
    def __init__(self, config: Settings = settings):
        self.vocabulary = Vocabulary(config)

    # -- applying changes ------------------------------------------------------------------

    async def apply(self, session: AsyncSession, event: Change) -> set[str]:
        """Applies one change and commits; see :meth:`apply_changes`."""
        roots = await self.apply_changes(session, [event])
        await session.commit()
        return roots

    async def apply_changes(self, session: AsyncSession, events: Iterable[Change]) -> set[str]:
        """Stores changes of the merged graph and re-derives the buildings they touch, each
        once. Does not commit. Returns the root node ids that were re-derived."""
        events = list(events)
        touched: set[str] = set()
        for event in events:
            touched |= await self._touched(session, event)
        # A node that goes takes its children's parent with it: an IFC tree whose IBPDI building
        # is gone is a building of its own from now on, and is re-derived right away.
        gone = {
            e.id
            for e in events
            if isinstance(e, NodeDeleted)
            or (isinstance(e, NodeUpserted) and self.vocabulary.kind(e.classification) is None)
        }
        touched |= await self._children_ids(session, gone & touched)
        roots = await self._roots(session, touched)

        for event in events:
            if isinstance(event, RelationChanged):
                await self._apply_relation(session, event)
            elif isinstance(event, NodeUpserted):
                await self._upsert_node(session, event)
            else:
                await self._delete_node(session, event.id)
        await session.flush()

        roots |= await self._roots(session, touched)
        # An IfcBuilding below a touched node may just have been linked into an IBPDI building
        # (no longer a building of its own) or unlinked from it (one again): it is not an
        # ancestor of the touched nodes, so it is re-derived explicitly.
        roots |= {b.id for b in await self._ifc_buildings_below(session, touched)}
        for root in sorted(roots):
            await self.sync_root(session, root)
        return roots

    async def _touched(self, session: AsyncSession, event: Change) -> set[str]:
        """The nodes whose buildings a change can alter. Most of an IFC model is walls, windows
        and their edges; those touch nothing."""
        v = self.vocabulary
        if isinstance(event, RelationChanged):
            if event.predicate.lower() not in v.predicates:
                return set()
            # A relation counts once both ends are there; until then the end that arrives later
            # brings it in.
            ends = {event.subject, event.object}
            held = await session.execute(select(GraphNode.id).where(GraphNode.id.in_(ends)))
            return ends if set(held.scalars()) == ends else set()
        if isinstance(event, NodeUpserted) and v.kind(event.classification) is not None:
            return {event.id}
        # Deleted, or upserted as something irrelevant: matters only if we hold the node.
        return {event.id} if await session.get(GraphNode, event.id) is not None else set()

    async def _upsert_node(self, session: AsyncSession, event: NodeUpserted):
        kind = self.vocabulary.kind(event.classification)
        node = await session.get(GraphNode, event.id)
        if kind is None:
            # Not anything a building is made of.
            if node is not None:
                await session.delete(node)
            return
        if node is None:
            node = GraphNode(id=event.id, properties={})
            session.add(node)
        node.use_case_id = event.use_case_id
        node.classification = event.classification
        node.properties = {
            uri.lower(): value for uri, value in event.properties.items() if value is not None
        }

    async def _delete_node(self, session: AsyncSession, node_id: str):
        # Its relations stay: they follow their own messages, and a relation counts only while
        # both ends exist.
        node = await session.get(GraphNode, node_id)
        if node is not None:
            await session.delete(node)

    async def _apply_relation(self, session: AsyncSession, event: RelationChanged):
        predicate = event.predicate.lower()
        if predicate not in self.vocabulary.predicates:
            return
        key = (event.subject, predicate, event.object)
        existing = await session.get(GraphRelation, key)
        if event.deleted:
            if existing is not None:
                await session.delete(existing)
        elif existing is None:
            session.add(GraphRelation(subject_id=key[0], predicate=key[1], object_id=key[2]))

    # -- where a node belongs ----------------------------------------------------------------

    async def _parents(self, session: AsyncSession, ids: set[str]) -> set[str]:
        parents: set[str] = set()
        for block in _blocks(ids):
            rows = await session.execute(
                select(GraphRelation.subject_id).where(GraphRelation.object_id.in_(block))
            )
            parents |= set(rows.scalars())
        return parents

    async def _children_ids(self, session: AsyncSession, ids: set[str]) -> set[str]:
        children: set[str] = set()
        for block in _blocks(ids):
            rows = await session.execute(
                select(GraphRelation.object_id).where(GraphRelation.subject_id.in_(block))
            )
            children |= set(rows.scalars())
        return children

    async def _kinds(self, session: AsyncSession, ids: set[str]) -> dict[str, str]:
        kinds = {}
        for block in _blocks(ids):
            rows = await session.execute(
                select(GraphNode.id, GraphNode.classification).where(GraphNode.id.in_(block))
            )
            for node_id, classification in rows:
                kind = self.vocabulary.kind(classification)
                if kind:
                    kinds[node_id] = kind
        return kinds

    async def _ancestors(self, session: AsyncSession, ids: set[str]) -> set[str]:
        seen = set(ids)
        frontier = set(ids)
        while frontier:
            frontier = await self._parents(session, frontier) - seen
            seen |= frontier
        return seen

    async def _roots(self, session: AsyncSession, ids: set[str]) -> set[str]:
        """The candidates for the bookable buildings the given nodes belong to: every IBPDI
        building and IfcBuilding above them (sync_root sorts out an IfcBuilding that belongs to
        an IBPDI building), and the buildings of touched addresses."""
        if not ids:
            return set()
        roots: set[str] = set()
        # An address sits above its building (address -> building), not below it.
        for _address, child in await self._children(session, ids, {self.vocabulary.address}):
            if self.vocabulary.kind(child.classification) == IBPDI_BUILDING:
                roots.add(child.id)
        kinds = await self._kinds(session, await self._ancestors(session, ids))
        roots |= {n for n, k in kinds.items() if k in (IBPDI_BUILDING, BUILDING)}
        return roots

    async def _ifc_buildings_below(
        self, session: AsyncSession, ids: Iterable[str]
    ) -> list[GraphNode]:
        """IfcBuildings linked from the given nodes, down through IfcProject / IfcSite."""
        v = self.vocabulary
        predicates = set(v.links) | {v.aggregates}
        found: list[GraphNode] = []
        frontier, seen = list(ids), set(ids)
        while frontier:
            children = await self._children(session, frontier, predicates)
            frontier = []
            for _parent, child in children:
                if child.id in seen:
                    continue
                seen.add(child.id)
                kind = v.kind(child.classification)
                if kind == BUILDING:
                    found.append(child)
                elif kind in (PROJECT, SITE):
                    frontier.append(child.id)
        return found

    async def _is_root(self, session: AsyncSession, node: GraphNode | None) -> bool:
        if node is None:
            return False
        kind = self.vocabulary.kind(node.classification)
        if kind == IBPDI_BUILDING:
            return True
        if kind != BUILDING:
            return False
        kinds = await self._kinds(session, await self._ancestors(session, {node.id}))
        return IBPDI_BUILDING not in kinds.values()

    # -- reading a building's tree -----------------------------------------------------------

    async def _children(
        self, session: AsyncSession, ids: Iterable[str], predicates: set[str]
    ) -> list[tuple[str, GraphNode]]:
        ids = list(ids)
        if not ids:
            return []
        rows = await session.execute(
            select(GraphRelation.subject_id, GraphNode)
            .join(GraphNode, GraphNode.id == GraphRelation.object_id)
            .where(GraphRelation.subject_id.in_(ids), GraphRelation.predicate.in_(predicates))
        )
        return [(subject, node) for subject, node in rows.all()]

    async def _read_tree(self, session: AsyncSession, root: GraphNode) -> _Tree:
        v = self.vocabulary
        tree = _Tree()

        # IfcBuildings: the root itself, or everything an IBPDI building links to, down through
        # IfcProject / IfcSite to the IfcBuildings.
        if v.kind(root.classification) == BUILDING:
            buildings = [root]
        else:
            buildings = await self._ifc_buildings_below(session, [root.id])
        tree.names = [n for b in buildings if (n := _first(b.properties, v.name))]

        for _parent, node in await self._children(
            session, [b.id for b in buildings], {v.aggregates}
        ):
            if v.kind(node.classification) == STOREY and node not in tree.storeys:
                tree.storeys.append(node)
            elif v.kind(node.classification) == SPACE:
                logger.debug("Space %s hangs directly on a building and is left out", node.id)
        storey_ids = [s.id for s in tree.storeys]
        for storey_id, node in await self._children(session, storey_ids, {v.aggregates}):
            if v.kind(node.classification) == SPACE:
                tree.spaces.setdefault(storey_id, []).append(node)
        space_storey = {s.id: st for st, spaces in tree.spaces.items() for s in spaces}

        containers = storey_ids + list(space_storey)
        for container, node in await self._children(session, containers, {v.contains}):
            if v.kind(node.classification) != FURNITURE:
                continue
            storey_id = space_storey.get(container, container)
            desks = tree.desks.setdefault(storey_id, [])
            if node not in desks:
                desks.append(node)
            if container in space_storey:
                tree.desk_space[node.id] = container
        return tree

    def _is_desk(self, node: GraphNode) -> bool:
        v = self.vocabulary
        for value in (_first(node.properties, v.object_type), _first(node.properties, v.name)):
            if value and v.desk.search(value):
                return True
        return False

    # -- deriving the booking rows -----------------------------------------------------------

    async def sync_root(self, session: AsyncSession, root_id: str) -> None:
        """Brings Building/Level/Room/Desk of one root in line with the projection."""
        building = await self._by_graph_id(session, Building, root_id)
        root = await session.get(GraphNode, root_id)
        if not await self._is_root(session, root):
            # Deleted, reclassified, or now linked into an IBPDI building: whoever owns its
            # storeys now picks them up; this row is no longer a building of its own.
            if building is not None and building.is_active:
                building.is_active = False
                await self._deactivate_below(session, building, keep_levels=set())
                await session.flush()
                # Publishes that its released rooms and desks are gone (PBI 9748).
                await apply_rules(session, building)
            return

        v = self.vocabulary
        tree = await self._read_tree(session, root)
        name = _first(root.properties, v.name) or next(iter(tree.names), None)
        if building is None:
            building = Building(graph_node_id=root_id, name="")
            session.add(building)
        building.name = name or f"Gebäude {root_id[:8]}"
        building.use_case_id = root.use_case_id
        building.is_active = True
        await self._apply_address(session, building, root)
        await session.flush()

        levels: dict[str, Level] = {}
        for index, storey in enumerate(
            sorted(tree.storeys, key=lambda s: (_first(s.properties, v.name) or "", s.id))
        ):
            level = await self._by_graph_id(session, Level, storey.id)
            if level is None:
                level = Level(graph_node_id=storey.id, building_id=building.id, name="")
                session.add(level)
            storey_name = _first(storey.properties, v.name) or _first(
                storey.properties, v.long_name
            )
            ordinal = storey_ordinal(storey_name)
            level.building_id = building.id
            level.name = storey_name or f"Geschoss {index + 1}"
            level.ordinal = ordinal if ordinal is not None else index
            level.global_id = _first(storey.properties, v.global_id)
            level.is_active = True
            levels[storey.id] = level
        await session.flush()

        rooms: dict[str, Room] = {}
        for storey_id, spaces in tree.spaces.items():
            for space in spaces:
                room = await self._by_graph_id(session, Room, space.id)
                if room is None:
                    room = Room(graph_node_id=space.id, level_id=levels[storey_id].id, name="")
                    session.add(room)
                short = _first(space.properties, v.name)
                long_name = _first(space.properties, v.long_name)
                global_id = _first(space.properties, v.global_id)
                room.level_id = levels[storey_id].id
                room.name = short or long_name or f"Raum {global_id or space.id[:8]}"
                # Only when the graph has one: otherwise the floor plan's LongName stays
                # (app.graph.geometry - the IFC Importer leaves it out of the graph).
                if long_name:
                    room.long_name = long_name if long_name != room.name else None
                room.area = _number(_first(space.properties, v.area))
                room.global_id = global_id
                room.is_active = True
                rooms[space.id] = room
        await session.flush()

        for storey_id, furniture in tree.desks.items():
            for node in furniture:
                desk = await self._by_graph_id(session, Desk, node.id)
                if desk is None:
                    desk = Desk(graph_node_id=node.id, name="")
                    session.add(desk)
                object_type = _first(node.properties, v.object_type)
                global_id = _first(node.properties, v.global_id)
                desk.level_id = levels[storey_id].id
                space_id = tree.desk_space.get(node.id)
                if space_id is not None:
                    desk.room_id = rooms[space_id].id
                elif desk.room_id is not None and desk.room_id not in {
                    r.id for r in rooms.values()
                }:
                    # The room it was placed in (by the graph or the floor plan) is gone.
                    desk.room_id = None
                desk.name = desk_display_name(
                    _first(node.properties, v.name), object_type, global_id
                )
                desk.object_type = object_type
                desk.global_id = global_id
                desk.matches_pattern = self._is_desk(node)
                desk.is_active = True
        await session.flush()

        await self._deactivate_below(
            session,
            building,
            keep_levels={lv.id for lv in levels.values()},
            keep_rooms={r.id for r in rooms.values()},
            keep_desks={n.id for ds in tree.desks.values() for n in ds},
        )
        if building.imdf_data:
            await link_geometry(session, building)
        await session.flush()
        await apply_rules(session, building)

    async def _apply_address(self, session: AsyncSession, building: Building, root: GraphNode):
        """Street, city and coordinates from the IBPDI address of the building, if it has one.

        The coordinates place an IFC model without a proper georeference: Revit writes its
        default site (Munich) into models that were never located, the HQ model included.
        """
        v = self.vocabulary
        rows = await session.execute(
            select(GraphNode)
            .join(GraphRelation, GraphRelation.subject_id == GraphNode.id)
            .where(GraphRelation.object_id == root.id, GraphRelation.predicate == v.address)
        )
        address = rows.scalars().first()
        if address is None:
            return
        props = address.properties or {}
        street = " ".join(
            p for p in (_by_name(props, v.street), _by_name(props, v.house_number)) if p
        )
        town = " ".join(p for p in (_by_name(props, v.postal_code), _by_name(props, v.city)) if p)
        building.address = ", ".join(p for p in (street, town) if p) or building.address
        latitude = _coordinate(_by_name(props, v.latitude), 90)
        longitude = _coordinate(_by_name(props, v.longitude), 180)
        if latitude is not None and longitude is not None:
            if (building.lat, building.lon) != (latitude, longitude) and building.imdf_source_id:
                await self._convert_again(session, building.imdf_source_id)
            building.lat, building.lon = latitude, longitude

    @staticmethod
    async def _convert_again(session: AsyncSession, source_id: str) -> None:
        """The floor plan was placed with other coordinates (often before the address arrived):
        its model goes back to waiting, and app.graph.ifc_models converts it again."""
        model = await session.get(IfcModel, source_id)
        if model is not None and model.status == READY:
            model.status = WAITING

    async def _deactivate_below(
        self,
        session: AsyncSession,
        building: Building,
        keep_levels: set,
        keep_rooms: set | None = None,
        keep_desks: set[str] | None = None,
    ) -> None:
        """Marks the graph rows of this building that are no longer in its tree as inactive.

        Rows that moved to another building are not touched: they already point elsewhere.
        """
        keep_rooms = keep_rooms or set()
        keep_desks = keep_desks or set()
        levels = (
            (
                await session.execute(
                    select(Level).where(
                        Level.building_id == building.id, Level.graph_node_id.is_not(None)
                    )
                )
            )
            .scalars()
            .all()
        )
        level_ids = [lv.id for lv in levels]
        for level in levels:
            if level.id not in keep_levels:
                level.is_active = False
        if not level_ids:
            return
        rooms = (
            (
                await session.execute(
                    select(Room).where(
                        Room.level_id.in_(level_ids), Room.graph_node_id.is_not(None)
                    )
                )
            )
            .scalars()
            .all()
        )
        for room in rooms:
            if room.id not in keep_rooms:
                room.is_active = False
        desks = (
            (
                await session.execute(
                    select(Desk).where(
                        Desk.level_id.in_(level_ids), Desk.graph_node_id.is_not(None)
                    )
                )
            )
            .scalars()
            .all()
        )
        for desk in desks:
            if desk.graph_node_id not in keep_desks:
                desk.is_active = False

    @staticmethod
    async def _by_graph_id(session: AsyncSession, model, graph_node_id: str):
        result = await session.execute(select(model).where(model.graph_node_id == graph_node_id))
        return result.scalar_one_or_none()
