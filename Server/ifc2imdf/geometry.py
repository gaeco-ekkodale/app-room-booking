# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""3D IFC geometry → 2D WGS84 GeoJSON polygon conversion."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from typing import Any

import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.util.placement
from pyproj import Transformer
from shapely.geometry import MultiPolygon, Polygon
from shapely.ops import unary_union
from shapely.validation import make_valid

from .parser import GeoOrigin, IFCExtract

logger = logging.getLogger(__name__)

# IfcOpenShell geometry settings: produce triangulated mesh, no openings needed for 2D
_GEOM_SETTINGS = ifcopenshell.geom.settings()
_GEOM_SETTINGS.set(_GEOM_SETTINGS.USE_WORLD_COORDS, True)
_GEOM_SETTINGS.set(_GEOM_SETTINGS.APPLY_DEFAULT_MATERIALS, False)


# ---------------------------------------------------------------------------
# Coordinate transformation helpers
# ---------------------------------------------------------------------------

def _build_transformer(origin: GeoOrigin) -> Transformer | None:
    """
    Build a pyproj Transformer from local project CRS to WGS84.

    If the origin has valid lat/lon we use a local azimuthal equidistant
    projection centred on the building origin. This gives sub-metre accuracy
    for typical building footprints (< 2 km).
    """
    if origin.latitude == 0.0 and origin.longitude == 0.0:
        logger.warning(
            "No georeferencing found in IFC. Output coordinates will be in local metres. "
            "Pass --lat / --lon to override."
        )
        return None

    # AEQD centred on the site origin
    proj_str = (
        f"+proj=aeqd +lat_0={origin.latitude} +lon_0={origin.longitude} "
        f"+x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs"
    )
    return Transformer.from_crs(proj_str, "EPSG:4326", always_xy=True)


def _apply_true_north(x: float, y: float, true_north_deg: float) -> tuple[float, float]:
    """Rotate local coords by true north offset (clockwise positive)."""
    if true_north_deg == 0.0:
        return x, y
    rad = math.radians(true_north_deg)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    return cos_a * x - sin_a * y, sin_a * x + cos_a * y


# ---------------------------------------------------------------------------
# Mesh → 2D polygon
# ---------------------------------------------------------------------------

def _mesh_to_2d_polygon(shape: Any) -> Polygon | None:
    """
    Reconstruct the 2D floor footprint from a triangulated IfcOpenShell mesh.

    Strategy: collect all triangles at floor level (min-Z + tolerance) and
    compute their union.  This preserves concave room outlines (L-shapes,
    T-shapes, etc.) which the previous convex-hull approach destroyed.

    Falls back to convex hull for elements that have no clearly identifiable
    floor triangles (e.g. some door representations).
    """
    try:
        verts = shape.geometry.verts  # flat: x0,y0,z0, x1,y1,z1, ...
        faces = shape.geometry.faces  # flat: i0,i1,i2, ... (triangle indices)

        n = len(verts) // 3
        pts = [(verts[j * 3], verts[j * 3 + 1], verts[j * 3 + 2]) for j in range(n)]

        if len(pts) < 3:
            return None

        # Floor triangles: all vertices must be within 30 cm of the minimum Z
        min_z = min(p[2] for p in pts)
        z_tol = 0.30

        triangles: list[Polygon] = []
        for i in range(0, len(faces), 3):
            i0, i1, i2 = faces[i], faces[i + 1], faces[i + 2]
            p0, p1, p2 = pts[i0], pts[i1], pts[i2]
            if max(p[2] for p in (p0, p1, p2)) <= min_z + z_tol:
                tri = Polygon([(p0[0], p0[1]), (p1[0], p1[1]), (p2[0], p2[1])])
                if tri.is_valid and not tri.is_empty and tri.area > 1e-8:
                    triangles.append(tri)

        if triangles:
            footprint = make_valid(unary_union(triangles))
            if isinstance(footprint, MultiPolygon):
                footprint = max(footprint.geoms, key=lambda p: p.area)
            if footprint.geom_type == "Polygon" and not footprint.is_empty:
                return footprint

        # Fallback: convex hull of all projected vertices (for doors / small elements)
        xy = [(verts[i], verts[i + 1]) for i in range(0, len(verts), 3)]
        if len(xy) < 3:
            return None
        from shapely.geometry import MultiPoint
        hull = MultiPoint(xy).convex_hull
        if hull.is_empty or hull.geom_type == "Point":
            return None
        if hull.geom_type == "LineString":
            return hull.buffer(0.05)
        return make_valid(hull)

    except Exception as exc:  # noqa: BLE001
        logger.debug("Mesh→polygon failed: %s", exc)
        return None


# ---------------------------------------------------------------------------
# Per-element geometry extraction
# ---------------------------------------------------------------------------

def _element_polygon(element: Any) -> Polygon | None:
    try:
        shape = ifcopenshell.geom.create_shape(_GEOM_SETTINGS, element)
        return _mesh_to_2d_polygon(shape)
    except Exception as exc:  # noqa: BLE001
        logger.debug("geom for %s failed: %s", element.GlobalId, exc)
        return None


def _door_opening_polygon(door_element: Any) -> Polygon | None:
    """Return the IfcOpeningElement footprint for a door (= wall gap, not door leaf).

    The opening element is the void carved into the wall, so its 2D footprint
    spans the full wall thickness — far more legible than the thin door-leaf slab.
    Falls back to None so the caller can try the door leaf as last resort.
    """
    try:
        fills_voids = getattr(door_element, "FillsVoids", None)
        if not fills_voids:
            return None
        for rel in fills_voids:
            opening = rel.RelatingOpeningElement
            if opening is None:
                continue
            poly = _element_polygon(opening)
            if poly and not poly.is_empty and poly.area > 1e-6:
                return poly
    except Exception as exc:  # noqa: BLE001
        logger.debug("Opening element for door %s: %s", door_element.GlobalId, exc)
    return None


# ---------------------------------------------------------------------------
# Local → WGS84 coordinate conversion
# ---------------------------------------------------------------------------

def _local_polygon_to_wgs84(
    poly: Polygon,
    transformer: Transformer | None,
    true_north_deg: float,
    elevation_offset: float = 0.0,
) -> list[list[float]] | None:
    """Convert a Shapely polygon in local metres to a WGS84 coordinate ring."""
    if poly is None or poly.is_empty:
        return None

    return [
        _local_point_to_wgs84(lx, ly, transformer, true_north_deg)
        for lx, ly in poly.exterior.coords
    ]


def _local_point_to_wgs84(
    x: float, y: float, transformer: Transformer | None, true_north_deg: float
) -> list[float]:
    rx, ry = _apply_true_north(x, y, true_north_deg)
    if transformer:
        lon, lat = transformer.transform(rx, ry)
        return [round(lon, 8), round(lat, 8)]
    # No georef: keep local metres as pseudo-coordinates
    return [round(rx, 4), round(ry, 4)]


def _stair_shape(parts: list[Any]) -> tuple[Polygon, tuple, tuple] | None:
    """Plan outline of a stair over all vertices of its parts, and the centres of its low end
    (where it starts) and its high end (where it arrives). The floor triangles alone
    (_element_polygon) are only the patch at the foot of the stair."""
    from shapely.geometry import MultiPoint

    pts: list[tuple[float, float, float]] = []
    for part in parts:
        try:
            verts = ifcopenshell.geom.create_shape(_GEOM_SETTINGS, part).geometry.verts
        except Exception as exc:  # noqa: BLE001
            logger.debug("geom for %s failed: %s", part.GlobalId, exc)
            continue
        pts.extend((verts[i], verts[i + 1], verts[i + 2]) for i in range(0, len(verts), 3))
    if len(pts) < 3:
        return None
    outline = MultiPoint([(x, y) for x, y, _z in pts]).convex_hull
    if outline.geom_type != "Polygon":
        return None

    def centre(z: float) -> tuple[float, float]:
        near = [(x, y) for x, y, pz in pts if abs(pz - z) <= 0.30]
        return sum(x for x, _ in near) / len(near), sum(y for _, y in near) / len(near)

    return outline, centre(min(p[2] for p in pts)), centre(max(p[2] for p in pts))


# ---------------------------------------------------------------------------
# Public: extract geometries from parsed IFC data
# ---------------------------------------------------------------------------

@dataclass
class ElementGeometry:
    element_id: str
    polygon_wgs84: list[list[float]] | None  # exterior ring coordinates
    # Stairs only: where the stair starts (low end) and where it arrives (high end).
    start_wgs84: list[float] | None = None
    end_wgs84: list[float] | None = None


@dataclass
class LevelGeometry:
    storey_id: str
    spaces: list[ElementGeometry]
    doors: list[ElementGeometry]
    footprint_wgs84: list[list[float]] | None  # merged footprint of all spaces
    fixtures: list[ElementGeometry] = field(default_factory=list)  # furniture footprints
    stairs: list[ElementGeometry] = field(default_factory=list)  # stair footprints (flights)


def extract_geometries(
    extract: IFCExtract,
    override_lat: float | None = None,
    override_lon: float | None = None,
) -> dict[str, LevelGeometry]:
    """
    Extract 2D WGS84 geometries for all spaces and doors, grouped by storey.

    Returns a dict mapping storey_id → LevelGeometry.
    """
    origin = extract.origin
    if override_lat is not None:
        origin.latitude = override_lat
    if override_lon is not None:
        origin.longitude = override_lon

    transformer = _build_transformer(origin)
    true_north = origin.true_north_deg

    # Index spaces and doors by storey
    storey_spaces: dict[str, list] = {s.id: [] for s in extract.storeys}
    storey_doors: dict[str, list] = {s.id: [] for s in extract.storeys}
    storey_furniture: dict[str, list] = {s.id: [] for s in extract.storeys}
    for item in extract.furniture:
        if item.storey_id in storey_furniture:
            storey_furniture[item.storey_id].append(item)

    for space in extract.spaces:
        if space.storey_id in storey_spaces:
            storey_spaces[space.storey_id].append(space)

    for door in extract.doors:
        if door.storey_id in storey_doors:
            storey_doors[door.storey_id].append(door)

    result: dict[str, LevelGeometry] = {}

    for storey in extract.storeys:
        sid = storey.id
        space_geoms: list[ElementGeometry] = []
        space_polys: list[Polygon] = []

        for space in storey_spaces.get(sid, []):
            poly = _element_polygon(space.ifc_element)
            if poly and not poly.is_empty:
                coords = _local_polygon_to_wgs84(poly, transformer, true_north, storey.elevation)
                space_geoms.append(ElementGeometry(space.id, coords))
                space_polys.append(poly)
            else:
                space_geoms.append(ElementGeometry(space.id, None))
                logger.debug("No geometry for space %s", space.id)

        door_geoms: list[ElementGeometry] = []
        for door in storey_doors.get(sid, []):
            # Prefer the IfcOpeningElement (wall void) over the door leaf:
            # the opening spans the full wall thickness, making it visible on the map.
            poly = _door_opening_polygon(door.ifc_element) or _element_polygon(door.ifc_element)
            if poly and not poly.is_empty:
                coords = _local_polygon_to_wgs84(poly, transformer, true_north, storey.elevation)
                door_geoms.append(ElementGeometry(door.id, coords))
            else:
                door_geoms.append(ElementGeometry(door.id, None))

        # Merge all space polygons into a single level footprint
        footprint = None
        if space_polys:
            try:
                merged = make_valid(unary_union(space_polys))
                footprint = _local_polygon_to_wgs84(
                    merged if merged.geom_type == "Polygon" else merged.convex_hull,
                    transformer, true_north, storey.elevation,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("Footprint merge failed for storey %s: %s", sid, exc)

        fixture_geoms: list[ElementGeometry] = []
        for item in storey_furniture.get(sid, []):
            poly = _element_polygon(item.ifc_element)
            if poly and not poly.is_empty:
                coords = _local_polygon_to_wgs84(poly, transformer, true_north, storey.elevation)
                fixture_geoms.append(ElementGeometry(item.id, coords))

        stair_geoms: list[ElementGeometry] = []
        for stair in (s for s in extract.stairs if s.storey_id == sid):
            shape = _stair_shape(stair.parts)
            if shape is None:
                continue
            outline, start, end = shape
            stair_geoms.append(ElementGeometry(
                stair.id,
                _local_polygon_to_wgs84(outline, transformer, true_north, storey.elevation),
                start_wgs84=_local_point_to_wgs84(*start, transformer, true_north),
                end_wgs84=_local_point_to_wgs84(*end, transformer, true_north),
            ))

        result[sid] = LevelGeometry(
            storey_id=sid,
            spaces=space_geoms,
            doors=door_geoms,
            footprint_wgs84=footprint,
            fixtures=fixture_geoms,
            stairs=stair_geoms,
        )
        logger.info(
            "Storey %s (%s): %d spaces with geometry, %d doors",
            storey.name, sid,
            sum(1 for g in space_geoms if g.polygon_wgs84),
            sum(1 for g in door_geoms if g.polygon_wgs84),
        )

    return result
