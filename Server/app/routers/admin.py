# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Admin settings per building: which rooms and which furniture can be booked.

Every change is applied through app.services.space_rules, the same rules the projection uses, so
the next update from the graph keeps the admin's choices.
"""

import uuid
from collections import defaultdict

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from ..models.building import Building
from ..models.desk import Desk
from ..models.level import Level
from ..models.room import Room
from ..routers.occupancy import natural_key
from ..schemas.admin import (
    BuildingSettings,
    BuildingSettingsUpdate,
    FurnitureSetting,
    FurnitureSettingUpdate,
    LevelSetting,
    RoomSetting,
    RoomSettingUpdate,
    SelectionUpdate,
    to_choice,
    to_override,
)
from ..services.space_rules import apply_rules
from .deps import DB, AdminUser

router = APIRouter(prefix="/admin", tags=["admin"])


async def _building(db, building_id: uuid.UUID) -> Building:
    building = await db.get(Building, building_id)
    if building is None or not building.is_active:
        raise HTTPException(status_code=404, detail="Building not found")
    return building


async def _building_of_level(db, level_id) -> Building:
    level = await db.get(Level, level_id)
    return await db.get(Building, level.building_id)


async def settings_of(db, building: Building) -> BuildingSettings:
    levels = (
        (
            await db.execute(
                select(Level)
                .where(Level.building_id == building.id, Level.is_active.is_(True))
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
                select(Room).where(Room.level_id.in_(level_ids), Room.is_active.is_(True))
            )
        )
        .scalars()
        .all()
    )
    furniture = (
        (
            await db.execute(
                select(Desk).where(Desk.level_id.in_(level_ids), Desk.is_active.is_(True))
            )
        )
        .scalars()
        .all()
    )

    def view(desk: Desk) -> FurnitureSetting:
        return FurnitureSetting(
            id=desk.id,
            name=desk.name,
            object_type=desk.object_type,
            matches_pattern=desk.matches_pattern,
            bookable=to_choice(desk.bookable_override),
            is_bookable=desk.is_bookable,
        )

    room_ids = {r.id for r in rooms}
    in_room: dict = defaultdict(list)
    on_level: dict = defaultdict(list)
    for desk in sorted(furniture, key=lambda d: natural_key(d.name)):
        if desk.room_id in room_ids:
            in_room[desk.room_id].append(view(desk))
        else:
            on_level[desk.level_id].append(view(desk))

    rooms_by_level: dict = defaultdict(list)
    for room in sorted(rooms, key=lambda r: natural_key(r.name)):
        rooms_by_level[room.level_id].append(
            RoomSetting(
                id=room.id,
                name=room.name,
                long_name=room.long_name,
                area=room.area,
                bookable=to_choice(room.bookable_override),
                is_bookable=room.is_bookable,
                open_plan=to_choice(room.open_plan_override),
                is_open_plan=room.is_open_plan,
                furniture=in_room.get(room.id, []),
            )
        )

    return BuildingSettings(
        id=building.id,
        name=building.name,
        rooms_bookable_default=building.rooms_bookable_default,
        desks_by_pattern=building.desks_by_pattern,
        levels=[
            LevelSetting(
                id=lv.id,
                name=lv.name,
                ordinal=lv.ordinal,
                rooms=rooms_by_level.get(lv.id, []),
                furniture=on_level.get(lv.id, []),
            )
            for lv in levels
        ],
    )


async def _save(db, building: Building) -> BuildingSettings:
    await db.flush()
    await apply_rules(db, building)
    await db.commit()
    return await settings_of(db, building)


@router.get("/buildings/{building_id}", response_model=BuildingSettings)
async def get_settings(building_id: uuid.UUID, db: DB, _: AdminUser):
    return await settings_of(db, await _building(db, building_id))


@router.patch("/buildings/{building_id}", response_model=BuildingSettings)
async def update_building(
    building_id: uuid.UUID, data: BuildingSettingsUpdate, db: DB, _: AdminUser
):
    building = await _building(db, building_id)
    if data.rooms_bookable_default is not None:
        building.rooms_bookable_default = data.rooms_bookable_default
    if data.desks_by_pattern is not None:
        building.desks_by_pattern = data.desks_by_pattern
    return await _save(db, building)


@router.patch("/buildings/{building_id}/selection", response_model=BuildingSettings)
async def update_selection(building_id: uuid.UUID, data: SelectionUpdate, db: DB, _: AdminUser):
    """Several rooms and furniture of the building at once, applied in one go."""
    if not data.rooms and not data.furniture:
        raise HTTPException(status_code=422, detail="Nothing selected")
    if data.bookable is None and data.open_plan is None:
        raise HTTPException(status_code=422, detail="Nothing to change")
    if data.open_plan is not None and not data.rooms:
        raise HTTPException(status_code=422, detail="The booking mode applies to rooms only")
    building = await _building(db, building_id)
    levels = select(Level.id).where(Level.building_id == building.id)

    rooms = (
        (await db.execute(select(Room).where(Room.id.in_(data.rooms), Room.level_id.in_(levels))))
        .scalars()
        .all()
    )
    desks = (
        (
            await db.execute(
                select(Desk).where(Desk.id.in_(data.furniture), Desk.level_id.in_(levels))
            )
        )
        .scalars()
        .all()
    )
    if len(rooms) != len(set(data.rooms)) or len(desks) != len(set(data.furniture)):
        raise HTTPException(status_code=404, detail="Not every selected item is in this building")

    for room in rooms:
        if data.bookable is not None:
            room.bookable_override = to_override(data.bookable)
        if data.open_plan is not None:
            room.open_plan_override = to_override(data.open_plan)
    if data.bookable is not None:
        for desk in desks:
            desk.bookable_override = to_override(data.bookable)
    return await _save(db, building)


@router.patch("/rooms/{room_id}", response_model=BuildingSettings)
async def update_room(room_id: uuid.UUID, data: RoomSettingUpdate, db: DB, _: AdminUser):
    room = await db.get(Room, room_id)
    if room is None:
        raise HTTPException(status_code=404, detail="Room not found")
    if data.bookable is not None:
        room.bookable_override = to_override(data.bookable)
    if data.open_plan is not None:
        room.open_plan_override = to_override(data.open_plan)
    return await _save(db, await _building_of_level(db, room.level_id))


@router.patch("/levels/{level_id}", response_model=BuildingSettings)
async def update_level(level_id: uuid.UUID, data: RoomSettingUpdate, db: DB, _: AdminUser):
    """Releases or locks every room of a storey at once (or returns them to "auto")."""
    level = await db.get(Level, level_id)
    if level is None:
        raise HTTPException(status_code=404, detail="Storey not found")
    rooms = (await db.execute(select(Room).where(Room.level_id == level_id))).scalars().all()
    for room in rooms:
        if data.bookable is not None:
            room.bookable_override = to_override(data.bookable)
        if data.open_plan is not None:
            room.open_plan_override = to_override(data.open_plan)
    return await _save(db, await db.get(Building, level.building_id))


@router.patch("/furniture/{desk_id}", response_model=BuildingSettings)
async def update_furniture(desk_id: uuid.UUID, data: FurnitureSettingUpdate, db: DB, _: AdminUser):
    desk = await db.get(Desk, desk_id)
    if desk is None or desk.level_id is None:
        raise HTTPException(status_code=404, detail="Furniture not found")
    desk.bookable_override = to_override(data.bookable)
    return await _save(db, await _building_of_level(db, desk.level_id))
