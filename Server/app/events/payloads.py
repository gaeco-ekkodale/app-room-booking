# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Event payloads: where a space is, in terms other apps know (graph ids, GlobalIds)."""

from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.booking import Booking, BookingStatus
from ..models.building import Building
from ..models.desk import Desk
from ..models.level import Level
from ..models.room import Room
from .outbox import (
    BOOKING_CANCELLED,
    SPACE_SETTINGS_CHANGED,
    TOPIC_BOOKINGS,
    TOPIC_SPACES,
    enqueue,
)


def as_utc(moment: datetime) -> datetime:
    """A timestamp in UTC; one without a zone counts as UTC (SQLite returns them so)."""
    return (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).astimezone(UTC)


async def _place(session: AsyncSession, room: Room | None, desk: Desk | None) -> dict:
    level_id = desk.level_id if desk is not None else room.level_id
    level = await session.get(Level, level_id) if level_id else None
    building = await session.get(Building, level.building_id) if level else None
    if desk is not None and room is None and desk.room_id is not None:
        room = await session.get(Room, desk.room_id)
    space = desk if desk is not None else room
    return {
        "Kind": "Desk" if desk is not None else "Room",
        "Id": str(space.id),
        "GraphNodeId": space.graph_node_id,
        "GlobalId": space.global_id,
        "Name": space.name,
        # Room name (IFC LongName) next to the number in Name, for a room or the desk's room.
        "RoomLongName": room.long_name if room is not None else None,
        "RoomId": str(room.id) if room is not None else None,
        "RoomGraphNodeId": room.graph_node_id if room is not None else None,
        "LevelGraphNodeId": level.graph_node_id if level else None,
        "LevelName": level.name if level else None,
        "BuildingId": str(building.id) if building else None,
        "BuildingGraphNodeId": building.graph_node_id if building else None,
        "UseCaseId": building.use_case_id if building else None,
    }


async def enqueue_space_change(session: AsyncSession, room: Room | None, desk: Desk | None):
    space = desk if desk is not None else room
    payload = await _place(session, room if desk is None else None, desk)
    payload.update(
        {
            "IsActive": space.is_active,
            "IsBookable": space.is_bookable,
            "IsOpenPlan": room.is_open_plan if desk is None else None,
        }
    )
    enqueue(session, TOPIC_SPACES, str(space.id), SPACE_SETTINGS_CHANGED, payload)


async def enqueue_booking(session: AsyncSession, booking: Booking, event_type: str):
    room = await session.get(Room, booking.room_id) if booking.room_id else None
    desk = await session.get(Desk, booking.desk_id) if booking.desk_id else None
    payload = await _place(session, room, desk)
    payload.update(
        {
            "BookingId": str(booking.id),
            "Status": booking.status.value,
            # Always UTC: the request may have used any offset, or none.
            "StartTime": as_utc(booking.start_time).isoformat(),
            "EndTime": as_utc(booking.end_time).isoformat(),
        }
    )
    key = str(booking.desk_id or booking.room_id)
    enqueue(session, TOPIC_BOOKINGS, key, event_type, payload)


async def enqueue_removal(session: AsyncSession, rooms: list[Room], desks: list[Desk]) -> None:
    """Announces rooms and desks that are deleted for good, before the rows go: each as no
    longer active, and each confirmed booking on them that has not ended as cancelled (the
    bookings go with the rows, ON DELETE CASCADE)."""
    for room in rooms:
        room.is_active = room.is_bookable = False
        await enqueue_space_change(session, room, None)
    for desk in desks:
        desk.is_active = desk.is_bookable = False
        await enqueue_space_change(session, None, desk)
    room_ids, desk_ids = [r.id for r in rooms], [d.id for d in desks]
    bookings = await session.execute(
        select(Booking).where(
            Booking.status == BookingStatus.confirmed,
            or_(Booking.room_id.in_(room_ids), Booking.desk_id.in_(desk_ids)),
        )
    )
    now = datetime.now(UTC)
    for booking in bookings.scalars():
        if as_utc(booking.end_time) <= now:
            continue
        booking.status = BookingStatus.cancelled
        await enqueue_booking(session, booking, BOOKING_CANCELLED)
