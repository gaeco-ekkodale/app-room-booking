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
from ..schemas.desk import DeskCreate, DeskRead, DeskUpdate
from ..services.space_rules import apply_rules
from .deps import DB, AdminUser, CurrentUser

router = APIRouter(prefix="/desks", tags=["desks"])


@router.get("/", response_model=list[DeskRead])
async def list_desks(
    db: DB,
    _: CurrentUser,
    room_id: uuid.UUID | None = None,
    level_id: uuid.UUID | None = None,
):
    query = select(Desk).where(Desk.is_active.is_(True)).order_by(Desk.name)
    if room_id is not None:
        query = query.where(Desk.room_id == room_id)
    if level_id is not None:
        query = query.where(Desk.level_id == level_id)
    result = await db.execute(query)
    return list(result.scalars().all())


@router.post("/", response_model=DeskRead, status_code=status.HTTP_201_CREATED)
async def create_desk(data: DeskCreate, db: DB, _: AdminUser):
    room = await db.get(Room, data.room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    if not room.is_open_plan:
        raise HTTPException(
            status_code=400, detail="Desks can only be added to open-plan rooms."
        )
    desk = Desk(**data.model_dump(), level_id=room.level_id)
    db.add(desk)
    await db.flush()
    # The building's release rules apply to a desk created by hand too.
    level = await db.get(Level, room.level_id)
    await apply_rules(db, await db.get(Building, level.building_id))
    await db.commit()
    await db.refresh(desk)
    return desk


@router.get("/{desk_id}", response_model=DeskRead)
async def get_desk(desk_id: uuid.UUID, db: DB, _: CurrentUser):
    desk = await db.get(Desk, desk_id)
    if desk is None:
        raise HTTPException(status_code=404, detail="Desk not found")
    return desk


@router.patch("/{desk_id}", response_model=DeskRead)
async def update_desk(desk_id: uuid.UUID, data: DeskUpdate, db: DB, _: AdminUser):
    desk = await db.get(Desk, desk_id)
    if desk is None:
        raise HTTPException(status_code=404, detail="Desk not found")
    for field, value in data.model_dump(exclude_none=True).items():
        setattr(desk, field, value)
    await db.commit()
    await db.refresh(desk)
    return desk


@router.delete("/{desk_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_desk(desk_id: uuid.UUID, db: DB, _: AdminUser):
    desk = await db.get(Desk, desk_id)
    if desk is None:
        raise HTTPException(status_code=404, detail="Desk not found")
    await enqueue_removal(db, [], [desk])
    await db.delete(desk)
    await db.commit()
