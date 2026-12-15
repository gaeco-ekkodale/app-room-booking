# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Assemble IMDF GeoJSON FeatureCollections from parsed IFC data + geometries."""

from __future__ import annotations

import json
import logging
import math
import uuid
import zipfile
from collections import defaultdict
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

from shapely.geometry import Polygon as ShapelyPolygon

from .geometry import ElementGeometry, LevelGeometry, extract_geometries
from .models import (
    AddressProperties,
    BuildingProperties,
    IMDFDataset,
    IMDFFeature,
    LevelProperties,
    OpeningProperties,
    Point,
    Polygon,
    RelationshipProperties,
    UnitCategory,
    UnitProperties,
    VenueProperties,
)
from .parser import IFCExtract, SpaceData

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Category mapping: IFC → IMDF
# ---------------------------------------------------------------------------

_PREDEFINED_TYPE_MAP: dict[str, UnitCategory] = {
    "OFFICE": UnitCategory.office,
    "MEETINGROOM": UnitCategory.conferenceroom,
    "CORRIDOR": UnitCategory.corridor,
    "TOILET": UnitCategory.restroom,
    "WC": UnitCategory.restroom,
    "STAIRS": UnitCategory.stairs,
    "STAIRCASE": UnitCategory.stairs,
    "ELEVATOR": UnitCategory.elevator,
    "LIFT": UnitCategory.elevator,
    "STORAGE": UnitCategory.storage,
    "LOBBY": UnitCategory.lobby,
}

_NAME_KEYWORD_MAP: dict[str, UnitCategory] = {
    "büro": UnitCategory.office,
    "office": UnitCategory.office,
    "konferenz": UnitCategory.conferenceroom,
    "besprechung": UnitCategory.conferenceroom,
    "meeting": UnitCategory.conferenceroom,
    "flur": UnitCategory.corridor,
    "korridor": UnitCategory.corridor,
    "corridor": UnitCategory.corridor,
    "wc": UnitCategory.restroom,
    "toilet": UnitCategory.restroom,
    "bad": UnitCategory.restroom,
    "treppe": UnitCategory.stairs,
    "stairs": UnitCategory.stairs,
    "aufzug": UnitCategory.elevator,
    "lift": UnitCategory.elevator,
    "lager": UnitCategory.storage,
    "keller": UnitCategory.storage,
    "storage": UnitCategory.storage,
    "foyer": UnitCategory.lobby,
    "lobby": UnitCategory.lobby,
    "eingang": UnitCategory.lobby,
}


def _map_category(space: SpaceData) -> UnitCategory:
    if space.predefined_type:
        cat = _PREDEFINED_TYPE_MAP.get(space.predefined_type.upper())
        if cat:
            return cat

    label = (space.long_name or space.name or "").lower()
    for keyword, cat in _NAME_KEYWORD_MAP.items():
        if keyword in label:
            return cat

    return UnitCategory.room


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------

def _make_polygon_geom(coords: list[list[float]]) -> Polygon | None:
    if not coords or len(coords) < 3:
        return None
    ring = coords if coords[0] == coords[-1] else coords + [coords[0]]
    return Polygon(coordinates=[ring])


def _centroid(coords: list[list[float]]) -> Point:
    xs = [c[0] for c in coords]
    ys = [c[1] for c in coords]
    return Point(coordinates=[sum(xs) / len(xs), sum(ys) / len(ys)])


# ---------------------------------------------------------------------------
# Feature builders
# ---------------------------------------------------------------------------

def _build_address(building_name: str) -> tuple[str, IMDFFeature]:
    addr_id = str(uuid.uuid4())
    feature = IMDFFeature(
        id=addr_id,
        geometry=None,
        properties=AddressProperties(
            address=building_name, category="address"
        ).model_dump(exclude_none=True),
    )
    return addr_id, feature


def _build_venue(
    extract: IFCExtract,
    address_id: str,
    level_geoms: dict[str, LevelGeometry],
) -> tuple[str, IMDFFeature]:
    venue_id = str(uuid.uuid4())

    ground_storey = next(
        (s for s in extract.storeys if s.ordinal == 0), None
    )
    geom = None
    if ground_storey and ground_storey.id in level_geoms:
        fp = level_geoms[ground_storey.id].footprint_wgs84
        geom = _make_polygon_geom(fp) if fp else None

    feature = IMDFFeature(
        id=venue_id,
        geometry=geom,
        properties=VenueProperties(
            name={"und": extract.building_name},
            category="venue",
            address_id=address_id,
        ).model_dump(exclude_none=True),
    )
    return venue_id, feature


def _build_building(
    extract: IFCExtract,
    address_id: str,
    venue_id: str,  # noqa: ARG001  (reserved for future linking)
    level_geoms: dict[str, LevelGeometry],
) -> tuple[str, IMDFFeature]:
    building_id = str(uuid.uuid4())

    ground_storey = next(
        (s for s in extract.storeys if s.ordinal == 0), None
    )
    geom = None
    if ground_storey and ground_storey.id in level_geoms:
        fp = level_geoms[ground_storey.id].footprint_wgs84
        geom = _make_polygon_geom(fp) if fp else None

    feature = IMDFFeature(
        id=building_id,
        geometry=geom,
        properties=BuildingProperties(
            name={"und": extract.building_name},
            # IMDF building categories are limited; "parking" is the
            # closest valid placeholder for a generic building.
            category="parking",
            address_id=address_id,
        ).model_dump(exclude_none=True),
    )
    return building_id, feature


def _build_levels(
    extract: IFCExtract,
    building_id: str,
    level_geoms: dict[str, LevelGeometry],
) -> list[tuple[str, IMDFFeature]]:
    results = []
    for storey in extract.storeys:
        geom = None
        display_point = None
        lg = level_geoms.get(storey.id)
        if lg and lg.footprint_wgs84:
            geom = _make_polygon_geom(lg.footprint_wgs84)
            display_point = _centroid(lg.footprint_wgs84)

        props = LevelProperties(
            name={"und": storey.name},
            short_name={"und": str(storey.ordinal)},
            ordinal=storey.ordinal,
            outdoor=False,
            building_ids=[building_id],
            display_point=display_point,
        )

        feature = IMDFFeature(
            id=storey.id,
            geometry=geom,
            properties=props.model_dump(exclude_none=True),
        )
        results.append((storey.id, feature))
    return results


def _build_units(
    extract: IFCExtract,
    level_geoms: dict[str, LevelGeometry],
) -> list[IMDFFeature]:
    space_geom_index: dict[str, ElementGeometry] = {}
    for lg in level_geoms.values():
        for eg in lg.spaces:
            space_geom_index[eg.element_id] = eg

    features = []
    for space in extract.spaces:
        eg = space_geom_index.get(space.id)
        coords = eg.polygon_wgs84 if eg else None
        geom = _make_polygon_geom(coords) if coords else None
        display_point = _centroid(coords) if coords else None

        display_name = space.long_name or space.name or None
        # The room number (IFC Name) next to the room name (LongName): IMDF's alt_name.
        number = space.name if space.long_name and space.name != space.long_name else None

        props = UnitProperties(
            name={"und": display_name} if display_name else None,
            alt_name={"und": number} if number else None,
            category=_map_category(space),
            level_id=space.storey_id,
            display_point=display_point,
            correlation_id=space.id,
        )

        features.append(IMDFFeature(
            id=space.id,
            geometry=geom,
            properties=props.model_dump(exclude_none=True),
        ))

    return features


def _build_fixtures(
    extract: IFCExtract,
    level_geoms: dict[str, LevelGeometry],
) -> list[IMDFFeature]:
    """Furniture as IMDF fixtures; the id is the IFC GlobalId, like units and levels."""
    names = {f.id: f for f in extract.furniture}
    features = []
    for lg in level_geoms.values():
        for eg in lg.fixtures:
            if not eg.polygon_wgs84:
                continue
            item = names.get(eg.element_id)
            label = (item.name or item.object_type) if item else None
            features.append(IMDFFeature(
                id=eg.element_id,
                geometry=_make_polygon_geom(eg.polygon_wgs84),
                properties={
                    "category": "furniture",
                    "name": {"und": label} if label else None,
                    "object_type": item.object_type if item else None,
                    "level_id": lg.storey_id,
                    "display_point": _centroid(eg.polygon_wgs84).model_dump(),
                },
            ))
    return features


def _build_openings(
    extract: IFCExtract,
    level_geoms: dict[str, LevelGeometry],
) -> list[IMDFFeature]:
    door_geom_index: dict[str, ElementGeometry] = {}
    for lg in level_geoms.values():
        for eg in lg.doors:
            door_geom_index[eg.element_id] = eg

    features = []
    for door in extract.doors:
        eg = door_geom_index.get(door.id)
        coords = eg.polygon_wgs84 if eg else None
        geom = _make_polygon_geom(coords) if coords else None
        display_point = _centroid(coords) if coords else None

        props = OpeningProperties(
            name={"und": door.name} if door.name else None,
            category="openarea",
            level_id=door.storey_id,
            display_point=display_point,
            correlation_id=door.id,
        )

        features.append(IMDFFeature(
            id=door.id,
            geometry=geom,
            properties=props.model_dump(exclude_none=True),
        ))

    return features


# ---------------------------------------------------------------------------
# Cross-level relationships for vertical circulation (stairs / elevators)
# ---------------------------------------------------------------------------

_VERTICAL_CATS = {UnitCategory.stairs.value, UnitCategory.elevator.value}


def _build_relationships(
    extract: IFCExtract,
    unit_features: list[IMDFFeature],
) -> list[IMDFFeature]:
    """Connect stairwell / elevator units that span multiple levels.

    Strategy:
    1. Filter to vertical-circulation units (stairs, elevator).
    2. Group by (category, normalised name).
    3. Within each group sort by level ordinal; for consecutive ordinal
       pairs use greedy nearest-centroid matching so buildings with
       multiple same-named stairwells are handled correctly.
    4. Emit one undirected traversable relationship per matched pair.
    """
    storey_ordinal: dict[str, int] = {
        s.id: s.ordinal for s in extract.storeys
    }

    # (category, name) → [(ordinal, unit_id, cx, cy)]
    Entry = tuple[int, str, float, float]
    groups: dict[tuple[str, str], list[Entry]] = defaultdict(list)

    for feature in unit_features:
        cat = feature.properties.get("category", "")
        if cat not in _VERTICAL_CATS:
            continue

        level_id = feature.properties.get("level_id", "")
        ordinal = storey_ordinal.get(level_id, -1)

        name_dict = feature.properties.get("name") or {}
        name = (name_dict.get("und") or "").strip().lower()

        dp = feature.properties.get("display_point") or {}
        raw = dp.get("coordinates") or [0.0, 0.0]
        cx, cy = float(raw[0]), float(raw[1])

        groups[(cat, name)].append((ordinal, feature.id, cx, cy))

    relationships: list[IMDFFeature] = []

    for (_cat, _name), entries in groups.items():
        if len(entries) < 2:
            continue

        by_ordinal: dict[int, list[tuple[str, float, float]]] = (
            defaultdict(list)
        )
        for ordinal, uid, cx, cy in entries:
            by_ordinal[ordinal].append((uid, cx, cy))

        sorted_ords = sorted(by_ordinal.keys())

        for i in range(len(sorted_ords) - 1):
            units_a = list(by_ordinal[sorted_ords[i]])
            units_b = list(by_ordinal[sorted_ords[i + 1]])

            matched_b: set[int] = set()
            for id_a, cx_a, cy_a in units_a:
                best_dist = math.inf
                best_j = -1
                for j, (_, cx_b, cy_b) in enumerate(units_b):
                    if j in matched_b:
                        continue
                    d = math.hypot(cx_a - cx_b, cy_a - cy_b)
                    if d < best_dist:
                        best_dist = d
                        best_j = j

                if best_j == -1:
                    continue

                matched_b.add(best_j)
                id_b = units_b[best_j][0]
                relationships.append(IMDFFeature(
                    id=str(uuid.uuid4()),
                    geometry=None,
                    properties=RelationshipProperties(
                        origin={"id": id_a, "feature_type": "unit"},
                        destination={"id": id_b, "feature_type": "unit"},
                    ).model_dump(),
                ))

    return relationships


def _build_stair_relationships(
    extract: IFCExtract,
    level_geoms: dict[str, LevelGeometry],
    unit_features: list[IMDFFeature],
) -> list[IMDFFeature]:
    """Connect storeys through stairs that are building elements, not stairwell spaces.

    A stair belongs to the storey it starts on and leads to the next one up. Its low end lies
    in a unit below (where it starts), its high end in a unit above (where it arrives) -
    those two get a traversable relationship, ``through`` the stair. Models without
    stairwell spaces (the HQ model, most Revit office models) can only be routed across
    storeys this way.
    """
    by_elevation = sorted(extract.storeys, key=lambda s: s.elevation)
    above = {s.id: by_elevation[i + 1].id for i, s in enumerate(by_elevation[:-1])}

    outlines: dict[str, list[tuple[ShapelyPolygon, str]]] = defaultdict(list)
    for feature in unit_features:
        geometry = feature.geometry
        if geometry is None:
            continue
        ring = geometry.coordinates[0] if hasattr(geometry, "coordinates") else None
        if not ring:
            continue
        outlines[feature.properties.get("level_id", "")].append((ShapelyPolygon(ring), feature.id))

    def unit_at(level_id: str, point) -> str | None:
        candidates = outlines.get(level_id, [])
        for outline, unit_id in candidates:
            if outline.contains(point):
                return unit_id
        # The stair may end just outside a room outline (the opening in the slab): nearest
        # room within 3e-5 degrees (about 2-3 m in Central Europe).
        nearest = min(candidates, key=lambda c: c[0].distance(point), default=None)
        if nearest is not None and nearest[0].distance(point) < 3e-5:
            return nearest[1]
        return None

    from shapely.geometry import Point as ShapelyPoint

    relationships: list[IMDFFeature] = []
    for level_id, lg in level_geoms.items():
        upper = above.get(level_id)
        if upper is None:
            continue
        for eg in lg.stairs:
            if not eg.polygon_wgs84:
                continue
            centre = ShapelyPolygon(eg.polygon_wgs84).centroid
            start = ShapelyPoint(*eg.start_wgs84) if eg.start_wgs84 else centre
            end = ShapelyPoint(*eg.end_wgs84) if eg.end_wgs84 else centre
            below_unit, above_unit = unit_at(level_id, start), unit_at(upper, end)
            if not below_unit or not above_unit:
                logger.debug(
                    "Stair %s connects no rooms (%s -> %s)", eg.element_id, below_unit, above_unit
                )
                continue
            relationships.append(IMDFFeature(
                id=str(uuid.uuid4()),
                geometry=None,
                properties=RelationshipProperties(
                    origin={"id": below_unit, "feature_type": "unit"},
                    destination={"id": above_unit, "feature_type": "unit"},
                    through={"id": eg.element_id, "feature_type": "fixture"},
                ).model_dump(),
            ))
    return relationships


# ---------------------------------------------------------------------------
# Same-level door relationships (room ↔ room via shared door opening)
# ---------------------------------------------------------------------------

# Small WGS84 buffer (~10 cm) to bridge floating-point gaps between the door
# opening polygon and adjacent room polygons.  At lat 50° this is ≈ 9×10⁻⁷ °
# latitude and ≈ 1.4×10⁻⁶ ° longitude – well below any real room dimension.
_DOOR_BUFFER_DEG = 1e-6


def _build_door_relationships(
    level_geoms: dict[str, LevelGeometry],
) -> list[IMDFFeature]:
    """Connect rooms on the same level that share a door opening.

    Strategy:
    1. Per storey: build a Shapely polygon for each space and door.
    2. Buffer each door polygon by a tiny amount to bridge precision gaps.
    3. Collect all spaces whose polygon intersects the buffered door.
    4. Exactly two hits → emit one undirected traversable relationship.
    5. Deduplicate: only one relationship per (room_a, room_b) pair even if
       two doors connect the same two rooms (double doors, etc.).
    """
    relationships: list[IMDFFeature] = []

    for lg in level_geoms.values():
        # Build space_id → Shapely polygon index for this storey
        space_polys: dict[str, ShapelyPolygon] = {}
        for eg in lg.spaces:
            if not eg.polygon_wgs84 or len(eg.polygon_wgs84) < 3:
                continue
            try:
                poly = ShapelyPolygon(eg.polygon_wgs84)
                if poly.is_valid and not poly.is_empty:
                    space_polys[eg.element_id] = poly
            except Exception:  # noqa: BLE001
                pass

        if len(space_polys) < 2:
            continue

        seen_pairs: set[tuple[str, str]] = set()

        for eg in lg.doors:
            if not eg.polygon_wgs84 or len(eg.polygon_wgs84) < 3:
                continue
            try:
                door_poly = ShapelyPolygon(eg.polygon_wgs84)
                if not door_poly.is_valid or door_poly.is_empty:
                    continue
                buffered = door_poly.buffer(_DOOR_BUFFER_DEG)

                hits = [
                    sid for sid, sp in space_polys.items()
                    if buffered.intersects(sp)
                ]

                if len(hits) != 2:
                    continue

                pair = (min(hits[0], hits[1]), max(hits[0], hits[1]))
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)

                relationships.append(IMDFFeature(
                    id=str(uuid.uuid4()),
                    geometry=None,
                    properties=RelationshipProperties(
                        origin={"id": pair[0], "feature_type": "unit"},
                        destination={"id": pair[1], "feature_type": "unit"},
                        through={"id": eg.element_id, "feature_type": "opening"},
                    ).model_dump(),
                ))
            except Exception:  # noqa: BLE001
                pass

    return relationships


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------

def _build_manifest(dataset: IMDFDataset, building_name: str) -> dict:
    return {
        "version": "1.0.0",
        "created": datetime.now(UTC).isoformat(),
        "language": "und",
        "filename": f"{building_name}.imdf.zip",
        "generated_by": "ifc2imdf converter",
        "extensions": [],
    }


# ---------------------------------------------------------------------------
# Top-level converter
# ---------------------------------------------------------------------------

def build_imdf_dataset(
    extract: IFCExtract,
    level_geoms: dict[str, LevelGeometry],
) -> IMDFDataset:
    dataset = IMDFDataset()

    addr_id, addr_feature = _build_address(extract.building_name)
    dataset.address.features.append(addr_feature)

    venue_id, venue_feature = _build_venue(extract, addr_id, level_geoms)
    dataset.venue.features.append(venue_feature)

    building_id, building_feature = _build_building(
        extract, addr_id, venue_id, level_geoms
    )
    dataset.building.features.append(building_feature)

    for _level_id, level_feature in _build_levels(
        extract, building_id, level_geoms
    ):
        dataset.level.features.append(level_feature)

    units = _build_units(extract, level_geoms)
    for unit in units:
        dataset.unit.features.append(unit)

    for opening in _build_openings(extract, level_geoms):
        dataset.opening.features.append(opening)

    for fixture in _build_fixtures(extract, level_geoms):
        dataset.fixture.features.append(fixture)

    for rel in _build_relationships(extract, units):
        dataset.relationship.features.append(rel)

    for rel in _build_door_relationships(level_geoms):
        dataset.relationship.features.append(rel)

    for rel in _build_stair_relationships(extract, level_geoms, units):
        dataset.relationship.features.append(rel)

    logger.info(
        "IMDF dataset: %d levels, %d units, %d openings, %d relationships, %d fixtures",
        len(dataset.level.features),
        len(dataset.unit.features),
        len(dataset.opening.features),
        len(dataset.relationship.features),
        len(dataset.fixture.features),
    )
    return dataset


def dataset_to_zip(dataset: IMDFDataset, building_name: str) -> bytes:
    """Serialize IMDFDataset to a ZIP archive in memory and return bytes."""
    buf = BytesIO()
    manifest = _build_manifest(dataset, building_name)
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "manifest.json", json.dumps(manifest, indent=2)
        )
        for fc_name, fc in [
            ("address", dataset.address),
            ("venue", dataset.venue),
            ("building", dataset.building),
            ("level", dataset.level),
            ("unit", dataset.unit),
            ("opening", dataset.opening),
            ("relationship", dataset.relationship),
            ("fixture", dataset.fixture),
        ]:
            zf.writestr(
                f"{fc_name}.geojson",
                json.dumps(fc.model_dump_geojson(), indent=2),
            )

    return buf.getvalue()


# ---------------------------------------------------------------------------
# One-shot conversion entry point
# ---------------------------------------------------------------------------

def convert(
    ifc_path: str | Path,
    override_lat: float | None = None,
    override_lon: float | None = None,
) -> tuple[bytes, str]:
    """Convert an IFC file to an IMDF ZIP archive.

    Returns (zip_bytes, building_name).
    """
    from .parser import parse_ifc

    extract = parse_ifc(ifc_path)
    level_geoms = extract_geometries(extract, override_lat, override_lon)
    dataset = build_imdf_dataset(extract, level_geoms)
    zip_bytes = dataset_to_zip(dataset, extract.building_name)
    return zip_bytes, extract.building_name
