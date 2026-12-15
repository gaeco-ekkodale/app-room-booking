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

from fastapi import APIRouter, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select

from ..events.payloads import enqueue_removal
from ..models.building import Building
from ..models.desk import Desk
from ..models.level import Level
from ..models.room import Room
from ..schemas.building import BuildingCreate, BuildingRead, BuildingUpdate
from ..schemas.level import LevelRead
from ..services.imdf_import import MAX_UPLOAD_BYTES, InvalidImdf, import_imdf
from .deps import DB, AdminUser, CurrentUser

router = APIRouter(prefix="/buildings", tags=["buildings"])


@router.get("/", response_model=list[BuildingRead])
async def list_buildings(db: DB, _: CurrentUser):
    result = await db.execute(
        select(Building).where(Building.is_active.is_(True)).order_by(Building.name)
    )
    return list(result.scalars().all())


@router.post(
    "/", response_model=BuildingRead, status_code=status.HTTP_201_CREATED
)
async def create_building(data: BuildingCreate, db: DB, _: AdminUser):
    building = Building(
        name=data.name, address=data.address, lat=data.lat, lon=data.lon
    )
    db.add(building)
    await db.commit()
    await db.refresh(building)
    return building


@router.post(
    "/import", response_model=BuildingRead, status_code=status.HTTP_201_CREATED
)
async def import_building(
    db: DB,
    _: AdminUser,
    file: UploadFile = File(..., description="IMDF ZIP archive"),
    name: str = Form(..., description="Building name (used if not in IMDF)"),
    address: str | None = Form(None),
    lat: float | None = Form(None, description="Latitude (WGS84)"),
    lon: float | None = Form(None, description="Longitude (WGS84)"),
):
    """Import an IMDF ZIP and create Building + Level + Room records."""
    if not file.filename or not file.filename.endswith(".zip"):
        raise HTTPException(
            status_code=400, detail="Only .zip files accepted"
        )
    zip_bytes = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(zip_bytes) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413, detail=f"The archive is larger than {MAX_UPLOAD_BYTES >> 20} MB."
        )
    try:
        return await import_imdf(
            db, zip_bytes, building_name=name, address=address, lat=lat, lon=lon
        )
    except InvalidImdf as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/{building_id}", response_model=BuildingRead)
async def get_building(building_id: uuid.UUID, db: DB, _: CurrentUser):
    building = await db.get(Building, building_id)
    if building is None:
        raise HTTPException(status_code=404, detail="Building not found")
    return building


@router.patch("/{building_id}", response_model=BuildingRead)
async def update_building(
    building_id: uuid.UUID, data: BuildingUpdate, db: DB, _: AdminUser
):
    building = await db.get(Building, building_id)
    if building is None:
        raise HTTPException(status_code=404, detail="Building not found")
    for field, value in data.model_dump(exclude_none=True).items():
        setattr(building, field, value)
    await db.commit()
    await db.refresh(building)
    return building


@router.delete("/{building_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_building(building_id: uuid.UUID, db: DB, _: AdminUser):
    building = await db.get(Building, building_id)
    if building is None:
        raise HTTPException(status_code=404, detail="Building not found")
    levels = select(Level.id).where(Level.building_id == building.id)
    rooms = (await db.execute(select(Room).where(Room.level_id.in_(levels)))).scalars().all()
    desks = (await db.execute(select(Desk).where(Desk.level_id.in_(levels)))).scalars().all()
    await enqueue_removal(db, list(rooms), list(desks))
    await db.delete(building)
    await db.commit()


@router.get("/{building_id}/levels", response_model=list[LevelRead])
async def list_levels(building_id: uuid.UUID, db: DB, _: CurrentUser):
    result = await db.execute(
        select(Level)
        .where(Level.building_id == building_id, Level.is_active.is_(True))
        .order_by(Level.ordinal, Level.name)
    )
    return list(result.scalars().all())
