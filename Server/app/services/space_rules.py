# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""What is bookable in a building: the admin's settings applied to rooms and furniture.

One place decides it, for the projection, the floor plan and the admin API alike:

* nothing is bookable until an admin releases it: a room is released when its override says
  so, otherwise when the building releases its rooms automatically (off by default);
* a piece of furniture is a bookable desk when its override says so, otherwise when the place it
  stands in is released (its room, or - without a room - the building's automatic release) and
  the building trusts the name pattern (``DESK_PATTERN``) and the furniture matches it;
* a room is open plan (booked per desk only) when its override says so, otherwise when it holds
  at least one bookable desk.

The effective values are stored on the rows (``is_bookable``, ``is_open_plan``) so every query can
filter on them. ``apply_rules`` returns what changed, which is published as an event (PBI 9748).
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..events.payloads import enqueue_space_change
from ..models.building import Building
from ..models.desk import Desk
from ..models.level import Level
from ..models.room import Room


@dataclass(frozen=True)
class SpaceChange:
    """A room or desk whose effective settings changed."""

    kind: str  # "room" | "desk"
    entity_id: object
    is_bookable: bool
    is_open_plan: bool | None  # rooms only


def room_bookable(room: Room, building: Building) -> bool:
    if room.bookable_override is not None:
        return room.bookable_override
    return building.rooms_bookable_default


def desk_bookable(desk: Desk, building: Building, room: Room | None) -> bool:
    if desk.bookable_override is not None:
        return desk.bookable_override
    released = room_bookable(room, building) if room is not None else (
        building.rooms_bookable_default
    )
    return released and building.desks_by_pattern and desk.matches_pattern


async def apply_rules(session: AsyncSession, building: Building) -> list[SpaceChange]:
    """Recomputes is_bookable / is_open_plan for every room and desk of the building."""
    level_ids = (
        (await session.execute(select(Level.id).where(Level.building_id == building.id)))
        .scalars()
        .all()
    )
    if not level_ids:
        return []
    rooms = (
        (await session.execute(select(Room).where(Room.level_id.in_(level_ids)))).scalars().all()
    )
    desks = (
        (await session.execute(select(Desk).where(Desk.level_id.in_(level_ids)))).scalars().all()
    )

    changes: list[SpaceChange] = []
    rooms_with_desks = set()
    room_by_id = {room.id: room for room in rooms}
    for desk in desks:
        bookable = desk.is_active and desk_bookable(desk, building, room_by_id.get(desk.room_id))
        if bookable and desk.room_id is not None:
            rooms_with_desks.add(desk.room_id)
        if bookable != desk.is_bookable:
            desk.is_bookable = bookable
            changes.append(SpaceChange("desk", desk.id, bookable, None))
            await enqueue_space_change(session, None, desk)

    for room in rooms:
        bookable = room.is_active and room_bookable(room, building)
        open_plan = (
            room.open_plan_override
            if room.open_plan_override is not None
            else room.id in rooms_with_desks
        )
        if bookable != room.is_bookable or open_plan != room.is_open_plan:
            room.is_bookable, room.is_open_plan = bookable, open_plan
            changes.append(SpaceChange("room", room.id, bookable, open_plan))
            await enqueue_space_change(session, room, None)
    return changes
