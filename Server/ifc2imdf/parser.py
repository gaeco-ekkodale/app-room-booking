# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""IFC file parsing and entity extraction using IfcOpenShell."""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import ifcopenshell
import ifcopenshell.geom
import ifcopenshell.util.element
import ifcopenshell.util.placement

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Data classes for extracted IFC data (geometry-agnostic)
# ---------------------------------------------------------------------------

@dataclass
class GeoOrigin:
    """Georeferencing origin extracted from IfcSite or IfcMapConversion."""
    latitude: float = 0.0
    longitude: float = 0.0
    elevation: float = 0.0
    true_north_deg: float = 0.0  # rotation vs. project north, degrees


@dataclass
class StoreyData:
    id: str
    name: str
    elevation: float
    ordinal: int
    ifc_element: Any


@dataclass
class SpaceData:
    id: str
    name: str
    long_name: str | None
    predefined_type: str | None
    storey_id: str
    ifc_element: Any


@dataclass
class DoorData:
    id: str
    name: str | None
    storey_id: str
    ifc_element: Any


@dataclass
class FurnitureData:
    id: str
    name: str | None
    object_type: str | None
    storey_id: str
    ifc_element: Any


@dataclass
class StairData:
    id: str
    name: str | None
    storey_id: str
    # What has a shape: the stair itself, or the flights it is assembled from (Revit).
    parts: list[Any]


@dataclass
class IFCExtract:
    origin: GeoOrigin
    storeys: list[StoreyData]
    spaces: list[SpaceData]
    doors: list[DoorData]
    building_name: str
    project_name: str
    # Keeps the opened file alive for as long as the extract is used. The ifc_element handles
    # above do not reference their file; once it is garbage-collected (ifcopenshell >= 0.9),
    # geometry creation on them reads freed memory and segfaults.
    model: Any = None
    # Placed on the floor plan as IMDF fixtures; RoomBooking finds desks among them.
    furniture: list[FurnitureData] = field(default_factory=list)
    # Stairs that are building elements rather than stairwell spaces; they connect storeys.
    stairs: list[StairData] = field(default_factory=list)


# ---------------------------------------------------------------------------
# DMS → decimal degrees helper
# ---------------------------------------------------------------------------

def _dms_to_decimal(dms: tuple) -> float:
    """Convert IfcCompoundPlaneAngleMeasure tuple (d, m, s[, μs]) to decimal degrees."""
    degrees, minutes, seconds = dms[0], dms[1], dms[2]
    micro = dms[3] if len(dms) > 3 else 0
    sign = -1 if degrees < 0 else 1
    return sign * (abs(degrees) + minutes / 60.0 + seconds / 3600.0 + micro / 3_600_000_000.0)


# ---------------------------------------------------------------------------
# True north extraction
# ---------------------------------------------------------------------------

def _true_north_degrees(ifc_model: ifcopenshell.file) -> float:
    """Return clockwise rotation from project north to true north in degrees."""
    for ctx in ifc_model.by_type("IfcGeometricRepresentationContext"):
        if hasattr(ctx, "TrueNorth") and ctx.TrueNorth:
            tn = ctx.TrueNorth
            if hasattr(tn, "DirectionRatios"):
                dx, dy = tn.DirectionRatios[0], tn.DirectionRatios[1]
                # angle of true north vector measured from +Y axis
                return math.degrees(math.atan2(dx, dy))
    return 0.0


# ---------------------------------------------------------------------------
# Georeferencing extraction
# ---------------------------------------------------------------------------

def _extract_origin(ifc_model: ifcopenshell.file) -> GeoOrigin:
    origin = GeoOrigin()

    # Prefer IfcMapConversion (IFC4+) — not present in IFC2X3
    try:
        map_conversions = ifc_model.by_type("IfcMapConversion")
    except RuntimeError:
        map_conversions = []
    for conv in map_conversions:
        origin.latitude = getattr(conv, "Northings", 0.0) or 0.0
        origin.longitude = getattr(conv, "Eastings", 0.0) or 0.0
        origin.elevation = getattr(conv, "OrthogonalHeight", 0.0) or 0.0
        logger.debug(
            "Georef via IfcMapConversion: lat=%s lon=%s", origin.latitude, origin.longitude
        )
        return origin

    # Fallback: IfcSite RefLatitude / RefLongitude (IFC2X3)
    sites = ifc_model.by_type("IfcSite")
    if sites:
        site = sites[0]
        if site.RefLatitude:
            origin.latitude = _dms_to_decimal(site.RefLatitude)
        if site.RefLongitude:
            origin.longitude = _dms_to_decimal(site.RefLongitude)
        if site.RefElevation:
            origin.elevation = site.RefElevation
        logger.debug("Georef via IfcSite: lat=%s lon=%s", origin.latitude, origin.longitude)

    origin.true_north_deg = _true_north_degrees(ifc_model)
    return origin


# ---------------------------------------------------------------------------
# Storey extraction
# ---------------------------------------------------------------------------

def _extract_storeys(ifc_model: ifcopenshell.file) -> list[StoreyData]:
    raw = ifc_model.by_type("IfcBuildingStorey")
    # Sort by elevation, assign ordinal starting at 0
    def elevation(s) -> float:
        try:
            return float(s.Elevation) if s.Elevation is not None else 0.0
        except (TypeError, ValueError):
            return 0.0

    sorted_storeys = sorted(raw, key=elevation)
    result = []
    for ordinal, s in enumerate(sorted_storeys):
        result.append(StoreyData(
            id=s.GlobalId,
            name=s.Name or f"Level {ordinal}",
            elevation=elevation(s),
            ordinal=ordinal,
            ifc_element=s,
        ))
    return result


# ---------------------------------------------------------------------------
# Space extraction
# ---------------------------------------------------------------------------

def _storey_of(space: Any, storey_map: dict[str, str]) -> str | None:
    """Walk containment to find the parent storey GlobalId."""
    for rel in getattr(space, "Decomposes", []) or []:
        parent = rel.RelatingObject
        if parent.is_a("IfcBuildingStorey"):
            return parent.GlobalId
        if parent.GlobalId in storey_map:
            return parent.GlobalId
    # Also check ContainedInStructure
    for rel in getattr(space, "ContainedInStructure", []) or []:
        structure = rel.RelatingStructure
        if structure.is_a("IfcBuildingStorey"):
            return structure.GlobalId
        if structure.is_a("IfcSpace"):
            # Furniture and doors placed in a space belong to the space's storey.
            return _storey_of(structure, storey_map)
    return None


def _extract_spaces(ifc_model: ifcopenshell.file, storey_ids: set[str]) -> list[SpaceData]:
    spaces = []
    for space in ifc_model.by_type("IfcSpace"):
        storey_id = _storey_of(space, storey_ids)
        if storey_id is None:
            # Assign to first storey as fallback
            storey_id = next(iter(storey_ids), "")
            logger.debug("Space %s has no storey, assigned to first", space.GlobalId)

        predefined = None
        if hasattr(space, "PredefinedType") and space.PredefinedType:
            predefined = str(space.PredefinedType)

        spaces.append(SpaceData(
            id=space.GlobalId,
            name=space.Name or "",
            long_name=getattr(space, "LongName", None),
            predefined_type=predefined,
            storey_id=storey_id,
            ifc_element=space,
        ))
    return spaces


# ---------------------------------------------------------------------------
# Door extraction
# ---------------------------------------------------------------------------

def _extract_doors(ifc_model: ifcopenshell.file, storey_ids: set[str]) -> list[DoorData]:
    doors = []
    for door in ifc_model.by_type("IfcDoor"):
        storey_id = _storey_of(door, storey_ids)
        if storey_id is None:
            storey_id = next(iter(storey_ids), "")
        doors.append(DoorData(
            id=door.GlobalId,
            name=getattr(door, "Name", None),
            storey_id=storey_id,
            ifc_element=door,
        ))
    return doors


def _extract_furniture(ifc_model: ifcopenshell.file, storey_ids: set[str]) -> list[FurnitureData]:
    furniture = []
    # IfcFurniture exists only from IFC4 on (by_type raises on IFC2X3); IfcFurnishingElement is
    # in both schemas and includes IfcFurniture.
    for element in ifc_model.by_type("IfcFurnishingElement"):
        storey_id = _storey_of(element, storey_ids)
        if storey_id is None:
            continue
        furniture.append(FurnitureData(
            id=element.GlobalId,
            name=getattr(element, "Name", None),
            object_type=getattr(element, "ObjectType", None),
            storey_id=storey_id,
            ifc_element=element,
        ))
    return furniture


def _extract_stairs(ifc_model: ifcopenshell.file, storey_ids: set[str]) -> list[StairData]:
    stairs = []
    for stair in ifc_model.by_type("IfcStair"):
        storey_id = _storey_of(stair, storey_ids)
        if storey_id is None:
            continue
        parts = [
            part for part in ifcopenshell.util.element.get_decomposition(stair)
            if part.is_a("IfcStairFlight")
        ]
        stairs.append(StairData(
            id=stair.GlobalId,
            name=getattr(stair, "Name", None),
            storey_id=storey_id,
            parts=parts or [stair],
        ))
    return stairs


# ---------------------------------------------------------------------------
# Building / project name helpers
# ---------------------------------------------------------------------------

def _building_name(ifc_model: ifcopenshell.file) -> str:
    buildings = ifc_model.by_type("IfcBuilding")
    if buildings:
        b = buildings[0]
        return b.Name or b.LongName or "Building"
    return "Building"


def _project_name(ifc_model: ifcopenshell.file) -> str:
    projects = ifc_model.by_type("IfcProject")
    if projects:
        return projects[0].Name or "Project"
    return "Project"


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def parse_ifc(path: str | Path) -> IFCExtract:
    """Load and parse an IFC file. Returns structured extract ready for conversion."""
    ifc_model = ifcopenshell.open(str(path))
    logger.info("Loaded IFC schema %s from %s", ifc_model.schema, path)

    origin = _extract_origin(ifc_model)
    storeys = _extract_storeys(ifc_model)
    storey_ids = {s.id for s in storeys}

    spaces = _extract_spaces(ifc_model, storey_ids)
    doors = _extract_doors(ifc_model, storey_ids)
    furniture = _extract_furniture(ifc_model, storey_ids)
    stairs = _extract_stairs(ifc_model, storey_ids)

    logger.info(
        "Extracted: %d storeys, %d spaces, %d doors",
        len(storeys), len(spaces), len(doors),
    )

    return IFCExtract(
        origin=origin,
        storeys=storeys,
        spaces=spaces,
        doors=doors,
        building_name=_building_name(ifc_model),
        project_name=_project_name(ifc_model),
        model=ifc_model,
        furniture=furniture,
        stairs=stairs,
    )
