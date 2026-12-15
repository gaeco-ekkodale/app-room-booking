# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""The projection on the shape of the gaeco test instance (use case 2-Building).

"ekkodale Headquarter" is an IBPDI building with two IFC trees: the uploaded model (storeys,
spaces, furniture on the storey) and a strand created by hand without names or geometry.
"""

import pytest
from sqlalchemy import select

from app.graph.projector import (
    GraphProjector,
    NodeDeleted,
    NodeUpserted,
    RelationChanged,
    desk_display_name,
    storey_ordinal,
)
from app.models.building import Building
from app.models.desk import Desk
from app.models.level import Level
from app.models.room import Room

IFC = "https://identifier.buildingsmart.org/uri/buildingsmart/ifc/4.3"
CLS = {
    "ibpdi": "https://ibpdi.org/ontology/2.0/Building",
    "building": f"{IFC}/class/IfcBuilding",
    "storey": f"{IFC}/class/IfcBuildingStorey",
    "space": f"{IFC}/class/IfcSpace",
    "furniture": f"{IFC}/class/IfcFurniture",
    "wall": f"{IFC}/class/IfcWall",
    "project": f"{IFC}/class/IfcProject",
    "site": f"{IFC}/class/IfcSite",
}
AGG = "https://gaeco.ekkodale.com/ontology/aggregates"
CONTAINS = "https://gaeco.ekkodale.com/ontology/containsElement"
LINK = "http://gaeco.example.org/links#BuildingHasIfcBuilding"
NAME = f"{IFC}/prop/Name"
UC = "5625a02b-b2a1-43e0-91ca-8c3206e6b0ee"


def node(node_id, kind, name=None, **props):
    properties = {f"{IFC}/prop/{k}": v for k, v in props.items()}
    if name is not None:
        key = "https://ibpdi.org/ontology/2.0/Building/Name" if kind == "ibpdi" else NAME
        properties[key] = name
    return NodeUpserted(node_id, CLS[kind], properties, UC)


def rel(subject, predicate, obj, _subject_kind=None, _object_kind=None, deleted=False):
    # The kinds only document the ends; a relation does not carry them.
    return RelationChanged(subject, predicate, obj, deleted)


HQ = [
    node("B", "ibpdi", "ekkodale Headquarter"),
    node("H", "building", "ekkodale Headquarter", GlobalId="1rqhtpJLX6rRbEvetmxT6x"),
    node("S0", "storey", "Ebene 0"),
    node("S-1", "storey", "Ebene -1"),
    node("R1", "space", "1", NetFloorArea="150"),
    node("R2", "space", "2", NetFloorArea="21,5"),
    node(
        "D1",
        "furniture",
        "Tisch 1200x800:Tisch 1200x800:2404339",
        ObjectType="Tisch 1200x800:Tisch 1200x800",
    ),
    node(
        "D2",
        "furniture",
        "Tisch 1600x1100:Tisch 1600x1100:2425476",
        ObjectType="Tisch 1600x1100:Tisch 1600x1100",
    ),
    node("K", "furniture", "Tischkicker:Tischkicker:2458876", ObjectType="Tischkicker:Tischkicker"),
    node("T", "furniture", "Bistrotisch:Bistrotisch:2446719", ObjectType="Bistrotisch:Bistrotisch"),
    # The hand-made strand: no names anywhere.
    node("M", "building"),
    node("SM", "storey"),
    node("RM", "space", "EG.001"),
    rel("B", LINK, "H", "ibpdi", "building"),
    rel("B", LINK, "M", "ibpdi", "building"),
    rel("H", AGG, "S0", "building", "storey"),
    rel("H", AGG, "S-1", "building", "storey"),
    rel("S0", AGG, "R1", "storey", "space"),
    rel("S0", AGG, "R2", "storey", "space"),
    rel("S0", CONTAINS, "D1", "storey", "furniture"),
    rel("S0", CONTAINS, "K", "storey", "furniture"),
    rel("S0", CONTAINS, "T", "storey", "furniture"),
    rel("R2", CONTAINS, "D2", "space", "furniture"),
    rel("M", AGG, "SM", "building", "storey"),
    rel("SM", AGG, "RM", "storey", "space"),
]


async def apply_all(db, events, projector=None):
    projector = projector or GraphProjector()
    for event in events:
        await projector.apply(db, event)
    return projector


async def rows(db, model, active=True):
    result = await db.execute(select(model).where(model.is_active.is_(active)))
    return {row.graph_node_id: row for row in result.scalars()}


async def bookable_desks(db):
    return {k: d for k, d in (await rows(db, Desk)).items() if d.is_bookable}


async def release_building(db, graph_node_id="B"):
    """What an admin does with "release rooms automatically"."""
    from app.services.space_rules import apply_rules

    building = (
        await db.execute(select(Building).where(Building.graph_node_id == graph_node_id))
    ).scalar_one()
    building.rooms_bookable_default = True
    await db.flush()
    await apply_rules(db, building)
    await db.commit()


async def test_ibpdi_building_collects_the_model_and_the_hand_made_strand(db):
    await apply_all(db, HQ)

    buildings = await rows(db, Building)
    assert list(buildings) == ["B"]
    assert buildings["B"].name == "ekkodale Headquarter"
    assert buildings["B"].use_case_id == UC

    levels = await rows(db, Level)
    assert {k: (v.name, v.ordinal) for k, v in levels.items()} == {
        "S0": ("Ebene 0", 0),
        "S-1": ("Ebene -1", -1),
        "SM": ("Geschoss 1", 0),
    }
    assert {lv.building_id for lv in levels.values()} == {buildings["B"].id}

    rooms = await rows(db, Room)
    assert {k: r.name for k, r in rooms.items()} == {"R1": "1", "R2": "2", "RM": "EG.001"}
    assert rooms["R2"].area == 21.5
    assert rooms["R1"].area == 150


async def test_nothing_is_bookable_until_released(db):
    await apply_all(db, HQ)

    assert not any(r.is_bookable for r in (await rows(db, Room)).values())
    assert await bookable_desks(db) == {}
    # The desks are recognised all the same, ready for the release.
    assert {k for k, d in (await rows(db, Desk)).items() if d.matches_pattern} == {"D1", "D2"}


async def test_only_desks_become_bookable_furniture(db):
    await apply_all(db, HQ)
    await release_building(db)

    desks = await bookable_desks(db)
    rooms = await rows(db, Room)
    levels = await rows(db, Level)

    assert set(desks) == {"D1", "D2"}  # not the table football, not the bistro table
    # ...which are still known (the admin can make them bookable), just not bookable.
    assert {"K", "T"} <= set(await rows(db, Desk))
    assert desks["D1"].name == "Tisch 1200x800 #2404339"
    # On the test instance furniture hangs on the storey: bookable, but in no room.
    assert desks["D1"].room_id is None
    assert desks["D1"].level_id == levels["S0"].id
    # Contained in a space: in that room, which therefore is booked per desk.
    assert desks["D2"].room_id == rooms["R2"].id
    assert rooms["R2"].is_open_plan
    assert not rooms["R1"].is_open_plan


async def test_relations_before_nodes_give_the_same_result(db):
    relations = [e for e in HQ if isinstance(e, RelationChanged)]
    nodes = [e for e in HQ if isinstance(e, NodeUpserted)]

    await apply_all(db, relations + nodes)
    await release_building(db)

    assert set(await rows(db, Room)) == {"R1", "R2", "RM"}
    assert set(await bookable_desks(db)) == {"D1", "D2"}
    assert (await rows(db, Building))["B"].name == "ekkodale Headquarter"


async def test_replay_changes_nothing(db):
    projector = await apply_all(db, HQ)
    before = {k: r.id for k, r in (await rows(db, Room)).items()}
    buildings_before = len((await db.execute(select(Building))).scalars().all())

    await apply_all(db, HQ, projector)

    assert {k: r.id for k, r in (await rows(db, Room)).items()} == before
    assert len((await db.execute(select(Building))).scalars().all()) == buildings_before
    assert set(await rows(db, Building)) == {"B"}


async def test_a_node_state_replaces_the_previous_one(db):
    await apply_all(db, HQ)

    await apply_all(db, [NodeUpserted("R2", CLS["space"], {NAME: "2.01"}, UC)])

    room = (await rows(db, Room))["R2"]
    assert room.name == "2.01"
    assert room.area is None


async def test_deleted_space_takes_its_desk_out(db):
    await apply_all(db, HQ)

    await apply_all(db, [NodeDeleted("R2")])

    assert "R2" in await rows(db, Room, active=False)
    assert "D2" in await rows(db, Desk, active=False)
    assert "D1" in await rows(db, Desk)


async def test_unlinked_strand_becomes_a_building_of_its_own(db):
    await apply_all(db, HQ)

    await apply_all(db, [rel("B", LINK, "M", "ibpdi", "building", deleted=True)])

    buildings = await rows(db, Building)
    assert set(buildings) == {"B", "M"}
    assert buildings["M"].name.startswith("Gebäude ")
    level = (await rows(db, Level))["SM"]
    assert level.building_id == buildings["M"].id


async def test_linking_a_building_folds_it_into_the_ibpdi_building(db):
    events = [e for e in HQ if not (isinstance(e, RelationChanged) and e.object == "M")]
    await apply_all(db, events)
    assert set(await rows(db, Building)) == {"B", "M"}

    await apply_all(db, [rel("B", LINK, "M", "ibpdi", "building")])

    assert set(await rows(db, Building)) == {"B"}
    assert "M" in await rows(db, Building, active=False)
    assert (await rows(db, Level))["SM"].building_id == (await rows(db, Building))["B"].id


async def test_imported_model_is_no_building_of_its_own_once_linked(db):
    # What the IFC Importer does: the model arrives first, the link from the IBPDI building to
    # its IfcBuilding last.
    model = [
        node("B", "ibpdi", "ekkodale Headquarter"),
        node("P", "project"),
        node("Si", "site"),
        node("H", "building", "ekkodale Headquarter"),
        node("S0", "storey", "Ebene 0"),
        rel("P", AGG, "Si", "project", "site"),
        rel("Si", AGG, "H", "site", "building"),
        rel("H", AGG, "S0", "building", "storey"),
    ]
    await apply_all(db, model)
    assert set(await rows(db, Building)) == {"B", "H"}

    await apply_all(db, [rel("B", LINK, "H", "ibpdi", "building")])

    assert set(await rows(db, Building)) == {"B"}
    assert (await rows(db, Level))["S0"].building_id == (await rows(db, Building))["B"].id

    await apply_all(db, [rel("B", LINK, "H", "ibpdi", "building", deleted=True)])

    assert set(await rows(db, Building)) == {"B", "H"}
    assert (await rows(db, Level))["S0"].building_id == (await rows(db, Building))["H"].id


async def test_walls_are_passed_by(db):
    await apply_all(db, HQ)
    projector = GraphProjector()

    touched = await projector.apply(db, node("W", "wall", "Wand"))
    touched |= await projector.apply(db, rel("S0", CONTAINS, "W", "storey", "wall"))

    assert touched == set()


@pytest.mark.parametrize(
    ("cls", "kind"),
    [
        ("IfcSpace", "space"),
        ("IfcSpaceINTERNAL", "space"),
        ("IfcFurnitureDESK", "furniture"),
        ("IfcFurnitureUSERDEFINED", "furniture"),
        # Other classes that only share the prefix.
        ("IfcSpaceHeater", None),
        ("IfcSpaceHeaterRADIATOR", None),
        ("IfcFurnitureType", None),
    ],
)
def test_predefined_types_count_other_classes_with_the_prefix_do_not(cls, kind):
    assert GraphProjector().vocabulary.kind(f"{IFC}/class/{cls}") == kind


async def test_reclassified_desk_is_no_longer_bookable(db):
    await apply_all(db, HQ)

    await apply_all(db, [NodeUpserted("D1", CLS["wall"], {}, UC)])

    assert "D1" in await rows(db, Desk, active=False)


@pytest.mark.parametrize(
    ("name", "ordinal"),
    [
        ("Ebene 0", 0),
        ("Ebene -1", -1),
        ("OG 2", 2),
        ("EG", 0),
        ("UG", -1),
        ("UG 2", -2),
        ("Dach", None),
    ],
)
def test_storey_ordinal(name, ordinal):
    assert storey_ordinal(name) == ordinal


def test_desk_display_name():
    assert desk_display_name("Tisch 1200x800:Tisch 1200x800:2404339", None, None) == (
        "Tisch 1200x800 #2404339"
    )
    assert desk_display_name(None, "Schreibtisch", None) == "Schreibtisch"
    assert desk_display_name(None, None, "abc") == "Tisch abc"


async def test_deleted_ibpdi_building_leaves_its_ifc_trees_as_buildings_of_their_own(db):
    await apply_all(db, HQ)

    await apply_all(db, [NodeDeleted("B")])

    buildings = await rows(db, Building)
    assert "B" in await rows(db, Building, active=False)
    # The uploaded model and the hand-made strand are still in the graph, now on their own.
    assert set(buildings) == {"H", "M"}
    assert buildings["H"].name == "ekkodale Headquarter"
    levels = await rows(db, Level)
    assert levels["S0"].building_id == buildings["H"].id
    assert levels["SM"].building_id == buildings["M"].id


async def test_deleted_building_tree_takes_rooms_and_desks_out(db):
    await apply_all(db, HQ)

    await apply_all(db, [NodeDeleted(n) for n in ("D1", "D2", "R1", "R2", "S0", "S-1", "H")])

    assert not {"R1", "R2"} & set(await rows(db, Room))
    assert not {"D1", "D2"} & set(await rows(db, Desk))
    assert "S0" in await rows(db, Level, active=False)
