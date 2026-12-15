# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Rooms and desks by their graph node: other apps (the InstanceService) know nodes, not our ids."""

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from ..models.booking import Booking, BookingStatus
from ..models.building import Building
from ..models.desk import Desk
from ..models.level import Level
from ..models.room import Room
from ..schemas.booking import UtcDateTime
from ..schemas.space import Refusal, SpaceAtNode
from ..services.booking import is_available
from .deps import DB, CurrentUser

router = APIRouter(prefix="/spaces", tags=["spaces"])


def _room_refusal(room: Room) -> Refusal | None:
    if not room.is_active:
        return "removed"
    if room.is_open_plan:
        return "open_plan"
    return None if room.is_bookable else "not_released"


def _desk_refusal(desk: Desk, room: Room | None) -> Refusal | None:
    if not desk.is_active:
        return "removed"
    if room is not None and not room.is_open_plan:
        return "whole_room"
    if desk.is_bookable:
        return None
    # The admin took it out, or it is no desk by its name and nobody said otherwise.
    if desk.bookable_override is None and not desk.matches_pattern:
        return "not_desk"
    return "not_released"


@router.get("/by-node/{node_id}", response_model=SpaceAtNode)
async def space_by_node(
    node_id: str,
    db: DB,
    user: CurrentUser,
    start_time: UtcDateTime | None = None,
    end_time: UtcDateTime | None = None,
):
    """The room or desk projected from a graph node, whether it can be booked and - with a
    window - whether it is free then. 404 when RoomBooking does not know the node."""
    if (start_time is None) != (end_time is None):
        raise HTTPException(status_code=400, detail="start_time and end_time go together")
    if start_time is not None and end_time <= start_time:
        raise HTTPException(status_code=400, detail="end_time must be after start_time")

    desk = (
        await db.execute(select(Desk).where(Desk.graph_node_id == node_id))
    ).scalar_one_or_none()
    if desk is None:
        room = (
            await db.execute(select(Room).where(Room.graph_node_id == node_id))
        ).scalar_one_or_none()
    else:
        # The room the desk stands in; a desk from the graph may hang on its storey only.
        room = await db.get(Room, desk.room_id) if desk.room_id is not None else None
    if desk is None and room is None:
        raise HTTPException(status_code=404, detail="No room or desk for this node")

    level_id = room.level_id if room is not None else desk.level_id
    level = await db.get(Level, level_id) if level_id is not None else None
    building = await db.get(Building, level.building_id) if level is not None else None

    if desk is not None:
        reason = _desk_refusal(desk, room)
        target = {"desk_id": desk.id}
    else:
        reason = _room_refusal(room)
        target = {"room_id": room.id}
    if reason is None and building is not None and not building.is_active:
        reason = "removed"

    space = SpaceAtNode(
        kind="desk" if desk is not None else "room",
        id=desk.id if desk is not None else room.id,
        name=desk.name if desk is not None else room.name,
        room_id=room.id if room is not None else None,
        room_name=room.name if room is not None else None,
        room_long_name=room.long_name if room is not None else None,
        level_id=level.id if level is not None else None,
        level_name=level.name if level is not None else None,
        building_id=building.id if building is not None else None,
        building_name=building.name if building is not None else None,
        bookable=reason is None,
        reason=reason,
    )
    if start_time is not None:
        space.free = await is_available(db, **target, start_time=start_time, end_time=end_time)
        column = Booking.desk_id if desk is not None else Booking.room_id
        space.my_booking_id = (
            await db.execute(
                select(Booking.id)
                .where(
                    column == space.id,
                    Booking.user_id == user.id,
                    Booking.status == BookingStatus.confirmed,
                    Booking.start_time < end_time,
                    Booking.end_time > start_time,
                )
                .order_by(Booking.start_time)
                .limit(1)
            )
        ).scalar_one_or_none()
    return space
