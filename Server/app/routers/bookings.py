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
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import and_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from ..events.outbox import BOOKING_CANCELLED, BOOKING_CHANGED
from ..events.payloads import as_utc, enqueue_booking
from ..models.booking import Booking, BookingStatus
from ..models.desk import Desk as DeskModel
from ..models.level import Level as LevelModel
from ..models.room import Room as RoomModel
from ..schemas.booking import (
    BookingBatchCreate,
    BookingCreate,
    BookingRead,
    BookingReadDetailed,
    BookingUpdate,
    UtcDateTime,
)
from ..services.booking import (
    BookingConflict,
    _lock_places,
    create_booking,
    create_bookings,
    is_available,
    is_overlap,
)
from .deps import DB, AdminUser, CurrentUser

router = APIRouter(prefix="/bookings", tags=["bookings"])

#: How far a new booking may start in the past: one step of the form's 15-minute time input.
PAST_GRACE = timedelta(minutes=15)


def reject_past(start_time: datetime) -> None:
    if as_utc(start_time) < datetime.now(UTC) - PAST_GRACE:
        raise HTTPException(status_code=422, detail="A booking cannot start in the past.")


@router.post("/", response_model=BookingRead, status_code=status.HTTP_201_CREATED)
async def book(data: BookingCreate, db: DB, current_user: CurrentUser):
    reject_past(data.start_time)
    try:
        booking = await create_booking(
            db,
            user_id=current_user.id,
            room_id=data.room_id,
            desk_id=data.desk_id,
            start_time=data.start_time,
            end_time=data.end_time,
            title=data.title,
            notes=data.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return booking


@router.post("/batch", response_model=list[BookingRead], status_code=status.HTTP_201_CREATED)
async def book_many(data: BookingBatchCreate, db: DB, current_user: CurrentUser):
    """Books every selected room/desk for one window - all or none. On a conflict nothing is
    booked and the 409 lists each place that could not be booked and why."""
    reject_past(data.start_time)
    try:
        return await create_bookings(
            db,
            user_id=current_user.id,
            targets=[(item.room_id, item.desk_id) for item in data.items],
            start_time=data.start_time,
            end_time=data.end_time,
            title=data.title,
            notes=data.notes,
        )
    except BookingConflict as conflict:
        raise HTTPException(
            status_code=409, detail={"message": str(conflict), "conflicts": conflict.conflicts}
        ) from conflict


@router.get("/me", response_model=list[BookingReadDetailed])
async def my_bookings(db: DB, current_user: CurrentUser):
    result = await db.execute(
        select(Booking)
        .where(Booking.user_id == current_user.id)
        .order_by(Booking.start_time.desc())
        .options(
            selectinload(Booking.room)
            .selectinload(RoomModel.level)
            .selectinload(LevelModel.building),
            selectinload(Booking.desk)
            .selectinload(DeskModel.room)
            .selectinload(RoomModel.level)
            .selectinload(LevelModel.building),
            selectinload(Booking.desk)
            .selectinload(DeskModel.level)
            .selectinload(LevelModel.building),
        )
    )
    bookings = list(result.scalars().all())
    detailed = []
    for b in bookings:
        d = BookingReadDetailed.model_validate(b)
        space = b.room or b.desk
        if space is not None:
            d.space_state = (
                "removed" if not space.is_active else "ok" if space.is_bookable else "locked"
            )
        if b.room:
            d.room_name = b.room.name
            d.room_long_name = b.room.long_name
            d.room_imdf_id = b.room.imdf_id
            if b.room.level:
                d.level_id = b.room.level.id
                d.level_name = b.room.level.name
                if b.room.level.building:
                    d.building_id = b.room.level.building.id
                    d.building_name = b.room.level.building.name
        elif b.desk:
            d.desk_name = b.desk.name
            desk_level = b.desk.level
            if desk_level is not None and not b.desk.room:
                # A desk from the graph may hang on its storey only.
                d.level_id = desk_level.id
                d.level_name = desk_level.name
                if desk_level.building:
                    d.building_id = desk_level.building.id
                    d.building_name = desk_level.building.name
            if b.desk.room:
                d.room_name = b.desk.room.name
                d.room_long_name = b.desk.room.long_name
                d.room_imdf_id = b.desk.room.imdf_id
                if b.desk.room.level:
                    d.level_id = b.desk.room.level.id
                    d.level_name = b.desk.room.level.name
                    if b.desk.room.level.building:
                        d.building_id = b.desk.room.level.building.id
                        d.building_name = b.desk.room.level.building.name
        detailed.append(d)
    return detailed


@router.get("/", response_model=list[BookingRead])
async def list_bookings(
    db: DB,
    _: AdminUser,
    room_id: uuid.UUID | None = None,
    desk_id: uuid.UUID | None = None,
    from_time: UtcDateTime | None = None,
    to_time: UtcDateTime | None = None,
):
    filters = []
    if room_id:
        filters.append(Booking.room_id == room_id)
    if desk_id:
        filters.append(Booking.desk_id == desk_id)
    if from_time:
        filters.append(Booking.end_time > from_time)
    if to_time:
        filters.append(Booking.start_time < to_time)
    query = select(Booking).order_by(Booking.start_time)
    if filters:
        query = query.where(and_(*filters))
    result = await db.execute(query)
    return list(result.scalars().all())


@router.get("/availability")
async def check_availability(
    db: DB,
    _: CurrentUser,
    start_time: UtcDateTime,
    end_time: UtcDateTime,
    room_id: uuid.UUID | None = Query(None),
    desk_id: uuid.UUID | None = Query(None),
) -> dict:
    if (room_id is None) == (desk_id is None):
        raise HTTPException(status_code=400, detail="Exactly one of room_id or desk_id required")
    available = await is_available(
        db, room_id=room_id, desk_id=desk_id, start_time=start_time, end_time=end_time
    )
    return {"available": available, "start_time": start_time, "end_time": end_time}


@router.get("/{booking_id}", response_model=BookingRead)
async def get_booking(booking_id: uuid.UUID, db: DB, current_user: CurrentUser):
    booking = await db.get(Booking, booking_id)
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found")
    if booking.user_id != current_user.id and current_user.role.value != "admin":
        raise HTTPException(status_code=403, detail="Not your booking")
    return booking


@router.patch("/{booking_id}", response_model=BookingRead)
async def update_booking(
    booking_id: uuid.UUID, data: BookingUpdate, db: DB, current_user: CurrentUser
):
    booking = await db.get(Booking, booking_id)
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found")
    if booking.user_id != current_user.id and current_user.role.value != "admin":
        raise HTTPException(status_code=403, detail="Not your booking")
    if booking.status == BookingStatus.cancelled:
        raise HTTPException(status_code=409, detail="Cancelled booking cannot be modified")
    # Cancelling through PATCH follows the DELETE rule: what has ended stays as it was.
    if data.status == BookingStatus.cancelled and as_utc(booking.end_time) <= datetime.now(UTC):
        raise HTTPException(status_code=409, detail="A booking that has ended cannot be cancelled.")

    new_start = data.start_time or booking.start_time
    new_end = data.end_time or booking.end_time

    if data.start_time or data.end_time:
        # The window as it will be: one new time alone can land on the wrong side of the other.
        if as_utc(new_start) >= as_utc(new_end):
            raise HTTPException(status_code=422, detail="start_time must be before end_time.")
        if data.start_time:
            reject_past(data.start_time)
        # The lock booking takes: a move and a booking of the same place cannot both pass.
        await _lock_places(db, [(booking.room_id, booking.desk_id)])
        # Moving a booking is booking the place again: it has to be released and still exist.
        space = (
            await db.get(RoomModel, booking.room_id)
            if booking.room_id
            else await db.get(DeskModel, booking.desk_id)
        )
        if space is not None and not (space.is_active and space.is_bookable):
            raise HTTPException(status_code=409, detail="The place cannot be booked any more.")
        if not await is_available(
            db,
            room_id=booking.room_id,
            desk_id=booking.desk_id,
            start_time=new_start,
            end_time=new_end,
            exclude_booking_id=booking.id,
        ):
            raise HTTPException(status_code=409, detail="Time slot not available")

    for field, value in data.model_dump(exclude_none=True).items():
        setattr(booking, field, value)
    try:
        # Consumers learn where and when: a cancellation is announced as one, a new title is not.
        if booking.status == BookingStatus.cancelled:
            await enqueue_booking(db, booking, BOOKING_CANCELLED)
        elif data.start_time or data.end_time:
            await enqueue_booking(db, booking, BOOKING_CHANGED)
        await db.commit()
    except IntegrityError as error:
        await db.rollback()
        if is_overlap(error):
            raise HTTPException(status_code=409, detail="Time slot not available") from error
        raise
    await db.refresh(booking)
    return booking


@router.delete("/{booking_id}", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_booking(booking_id: uuid.UUID, db: DB, current_user: CurrentUser):
    booking = await db.get(Booking, booking_id)
    if booking is None:
        raise HTTPException(status_code=404, detail="Booking not found")
    if booking.user_id != current_user.id and current_user.role.value != "admin":
        raise HTTPException(status_code=403, detail="Not your booking")
    if as_utc(booking.end_time) <= datetime.now(UTC):
        raise HTTPException(status_code=409, detail="A booking that has ended cannot be cancelled.")
    if booking.status != BookingStatus.cancelled:
        booking.status = BookingStatus.cancelled
        await enqueue_booking(db, booking, BOOKING_CANCELLED)
    await db.commit()
