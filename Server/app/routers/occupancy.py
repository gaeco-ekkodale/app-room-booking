# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

import re
import uuid
from collections import defaultdict

from fastapi import APIRouter, HTTPException
from sqlalchemy import or_, select

from ..models.booking import Booking, BookingStatus
from ..models.building import Building
from ..models.desk import Desk
from ..models.level import Level
from ..models.room import Room
from ..schemas.booking import UtcDateTime
from ..schemas.occupancy import (
    BuildingOccupancy,
    DeskOccupancy,
    LevelOccupancy,
    RoomOccupancy,
)
from .deps import DB, CurrentUser

router = APIRouter(prefix="/buildings", tags=["occupancy"])


def natural_key(name: str) -> list:
    """Sorts "2" before "10" and "Tisch #2" before "Tisch #10"."""
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", name)]


@router.get("/{building_id}/occupancy", response_model=BuildingOccupancy)
async def building_occupancy(
    building_id: uuid.UUID,
    db: DB,
    user: CurrentUser,
    start_time: UtcDateTime,
    end_time: UtcDateTime,
):
    """Every bookable room and desk of a building, and whether it is free in the window."""
    if end_time <= start_time:
        raise HTTPException(status_code=400, detail="end_time must be after start_time")
    building = await db.get(Building, building_id)
    if building is None or not building.is_active:
        raise HTTPException(status_code=404, detail="Building not found")

    levels = (
        (
            await db.execute(
                select(Level)
                .where(Level.building_id == building_id, Level.is_active.is_(True))
                .order_by(Level.ordinal, Level.name)
            )
        )
        .scalars()
        .all()
    )
    level_ids = [lv.id for lv in levels]
    rooms = (
        (
            await db.execute(
                select(Room)
                .where(Room.level_id.in_(level_ids), Room.is_active.is_(True))
                .order_by(Room.name)
            )
        )
        .scalars()
        .all()
    )
    rooms = sorted(rooms, key=lambda r: natural_key(r.name))
    room_ids = [r.id for r in rooms]
    desks = (
        (
            await db.execute(
                select(Desk)
                .where(
                    or_(Desk.level_id.in_(level_ids), Desk.room_id.in_(room_ids)),
                    Desk.is_active.is_(True),
                    Desk.is_bookable.is_(True),
                )
                .order_by(Desk.name)
            )
        )
        .scalars()
        .all()
    )

    desks = sorted(desks, key=lambda d: natural_key(d.name))

    booked = (
        await db.execute(
            select(Booking.room_id, Booking.desk_id, Booking.user_id, Booking.id).where(
                Booking.status == BookingStatus.confirmed,
                Booking.start_time < end_time,
                Booking.end_time > start_time,
                or_(Booking.room_id.in_(room_ids), Booking.desk_id.in_([d.id for d in desks])),
            )
            .order_by(Booking.start_time)
        )
    ).all()
    taken: set[uuid.UUID] = set()
    mine: dict[uuid.UUID, uuid.UUID] = {}
    for room_id, desk_id, user_id, booking_id in booked:
        target = room_id or desk_id
        taken.add(target)
        if user_id == user.id:
            # Several of mine in the window: the earliest one, not whichever came last.
            mine.setdefault(target, booking_id)

    # A room booked as a whole takes its desks, a booked desk takes its room (as in
    # is_available). Desks are only listed in open-plan rooms: elsewhere they cannot be booked.
    open_plan = {r.id for r in rooms if r.is_open_plan}
    desk_room = {d.id: d.room_id for d in desks if d.room_id is not None}
    taken |= {desk for desk, room in desk_room.items() if room in taken}
    taken |= {room for desk, room in desk_room.items() if desk in taken and room not in open_plan}

    def desk_view(desk: Desk) -> DeskOccupancy:
        return DeskOccupancy(
            id=desk.id, name=desk.name, free=desk.id not in taken, my_booking_id=mine.get(desk.id)
        )

    room_level = {r.id: r.level_id for r in rooms}
    desks_by_room: dict[uuid.UUID, list[DeskOccupancy]] = defaultdict(list)
    loose_desks: dict[uuid.UUID, list[DeskOccupancy]] = defaultdict(list)
    for desk in desks:
        if desk.room_id in room_level:
            if desk.room_id in open_plan:
                desks_by_room[desk.room_id].append(desk_view(desk))
        elif desk.level_id is not None:
            loose_desks[desk.level_id].append(desk_view(desk))

    rooms_by_level: dict[uuid.UUID, list[RoomOccupancy]] = defaultdict(list)
    for room in rooms:
        # Offered when it can be booked as a whole, or when it holds bookable desks.
        if not (room.is_bookable or desks_by_room.get(room.id)):
            continue
        rooms_by_level[room.level_id].append(
            RoomOccupancy(
                id=room.id,
                name=room.name,
                long_name=room.long_name,
                area=room.area,
                capacity=room.capacity,
                is_open_plan=room.is_open_plan,
                has_geometry=room.geometry is not None,
                free=room.id not in taken,
                my_booking_id=mine.get(room.id),
                desks=desks_by_room.get(room.id, []),
            )
        )

    return BuildingOccupancy(
        building_id=building.id,
        building_name=building.name,
        has_geometry=building.imdf_data is not None,
        start_time=start_time,
        end_time=end_time,
        levels=[
            LevelOccupancy(
                id=lv.id,
                name=lv.name,
                ordinal=lv.ordinal,
                rooms=rooms_by_level.get(lv.id, []),
                desks=loose_desks.get(lv.id, []),
            )
            for lv in levels
        ],
    )
