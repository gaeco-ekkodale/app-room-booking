# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

import uuid

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from ..events.payloads import enqueue_removal
from ..models.building import Building
from ..models.desk import Desk
from ..models.level import Level
from ..models.room import Room
from ..schemas.room import RoomCreate, RoomRead, RoomUpdate
from ..services.space_rules import apply_rules
from .deps import DB, AdminUser, CurrentUser

router = APIRouter(prefix="/rooms", tags=["rooms"])


@router.get("/", response_model=list[RoomRead])
async def list_rooms(db: DB, _: CurrentUser, level_id: uuid.UUID | None = None):
    query = select(Room).where(Room.is_active.is_(True)).order_by(Room.name)
    if level_id is not None:
        query = query.where(Room.level_id == level_id)
    result = await db.execute(query)
    return list(result.scalars().all())


@router.post("/", response_model=RoomRead, status_code=status.HTTP_201_CREATED)
async def create_room(data: RoomCreate, db: DB, _: AdminUser):
    room = Room(**data.model_dump())
    # An open-plan room created by hand is the admin's pin, like PATCH is_open_plan.
    if data.is_open_plan:
        room.open_plan_override = True
    db.add(room)
    await db.flush()
    level = await db.get(Level, room.level_id)
    if level is not None:
        # The building's release rules apply to a room created by hand too.
        await apply_rules(db, await db.get(Building, level.building_id))
    await db.commit()
    await db.refresh(room)
    return room


@router.get("/{room_id}", response_model=RoomRead)
async def get_room(room_id: uuid.UUID, db: DB, _: CurrentUser):
    room = await db.get(Room, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    return room


@router.patch("/{room_id}", response_model=RoomRead)
async def update_room(room_id: uuid.UUID, data: RoomUpdate, db: DB, _: AdminUser):
    room = await db.get(Room, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    changes = data.model_dump(exclude_none=True, exclude={"reset_open_plan", "is_open_plan"})
    for field, value in changes.items():
        setattr(room, field, value)
    # The open-plan flag is always the admin's pin or derived from the desks (space_rules).
    if data.is_open_plan is not None:
        room.open_plan_override = data.is_open_plan
    if data.reset_open_plan:
        room.open_plan_override = None
    level = await db.get(Level, room.level_id)
    building = await db.get(Building, level.building_id)
    await db.flush()
    await apply_rules(db, building)
    await db.commit()
    await db.refresh(room)
    return room


@router.delete("/{room_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_room(room_id: uuid.UUID, db: DB, _: AdminUser):
    room = await db.get(Room, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    desks = (await db.execute(select(Desk).where(Desk.room_id == room.id))).scalars().all()
    await enqueue_removal(db, [room], list(desks))
    await db.delete(room)
    await db.commit()
