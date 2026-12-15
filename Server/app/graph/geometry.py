# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Puts the floor plan of a building's IFC model onto its booking rows.

The IMDF the converter writes keys levels, units and fixtures by IFC GlobalId, and the graph
carries the GlobalId as a property - so a storey, a space and a desk find their shapes by that
id, whichever import created them. Desks the graph leaves without a room (furniture contained
in the storey, as on the gaeco test instance) are placed in the room whose outline holds them.

Idempotent and cheap: it runs after every re-derivation of a building that has a floor plan,
so rows that arrive after the model still get their shapes.
"""

from __future__ import annotations

import logging

from shapely.geometry import Point, shape
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.building import Building
from ..models.desk import Desk
from ..models.level import Level
from ..models.room import Room
from ..services.space_rules import apply_rules

logger = logging.getLogger(__name__)


def _features(imdf: dict, kind: str) -> list[dict]:
    collection = imdf.get(kind) or {}
    return [f for f in collection.get("features", []) if f.get("id")]


def _und(label) -> str | None:
    """The text of an IMDF label ({"und": "..."} or another language)."""
    if isinstance(label, dict):
        return next((v for v in label.values() if v), None)
    return label or None


async def link_geometry(session: AsyncSession, building: Building) -> None:
    imdf = building.imdf_data
    if not imdf:
        return

    levels = (
        (await session.execute(select(Level).where(Level.building_id == building.id)))
        .scalars()
        .all()
    )
    level_by_gid = {lv.global_id: lv for lv in levels if lv.global_id}
    level_ids = [lv.id for lv in levels]
    rooms = (
        (await session.execute(select(Room).where(Room.level_id.in_(level_ids)))).scalars().all()
    )
    room_by_gid = {r.global_id: r for r in rooms if r.global_id}
    desks = (
        (await session.execute(select(Desk).where(Desk.level_id.in_(level_ids)))).scalars().all()
    )
    desk_by_gid = {d.global_id: d for d in desks if d.global_id}

    for feature in _features(imdf, "level"):
        level = level_by_gid.get(feature["id"])
        if level is not None:
            level.imdf_id = feature["id"]
            level.footprint = feature.get("geometry")

    # Unit outlines per level, for placing desks without a room.
    outlines: dict[str, list[tuple[object, Room]]] = {}
    for feature in _features(imdf, "unit"):
        room = room_by_gid.get(feature["id"])
        if room is None:
            continue
        room.imdf_id = feature["id"]
        room.geometry = feature.get("geometry")
        # The IFC Importer does not put LongName into the graph (bug 9760); the floor plan has
        # it - as the unit's name, with the number (IFC Name) as alt_name.
        props = feature.get("properties") or {}
        number = _und(props.get("alt_name"))
        long_name = _und(props.get("name"))
        # While the graph has no LongName the floor plan is its only source, so its current
        # version wins - a renamed or removed LongName arrives with the next upload.
        room.long_name = long_name if number and long_name and long_name != room.name else None
        if room.geometry:
            try:
                outlines.setdefault(str(room.level_id), []).append((shape(room.geometry), room))
            except Exception as error:  # noqa: BLE001
                logger.debug("Unusable outline for room %s: %s", room.id, error)

    placed = 0
    for feature in _features(imdf, "fixture"):
        desk = desk_by_gid.get(feature["id"])
        if desk is None:
            continue
        desk.geometry = feature.get("geometry")
        if desk.room_id is not None:
            continue
        point = (feature.get("properties") or {}).get("display_point") or {}
        coordinates = point.get("coordinates")
        if not coordinates:
            continue
        location = Point(coordinates[0], coordinates[1])
        for outline, room in outlines.get(str(desk.level_id), []):
            if outline.contains(location):
                desk.room_id = room.id
                placed += 1
                break

    if placed:
        # Open plan follows from the placed desks; space_rules.apply_rules recomputes it.
        await session.flush()
        await apply_rules(session, building)
        logger.info("Placed %d desk(s) of %s in rooms by the floor plan", placed, building.name)
