# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Booking business logic: availability checks and booking creation."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import and_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..events.outbox import BOOKING_CREATED
from ..events.payloads import enqueue_booking
from ..models.booking import Booking, BookingStatus
from ..models.desk import Desk
from ..models.room import Room

TAKEN = "The requested time slot is not available."
#: SQLSTATE exclusion_violation: ex_booking_room_overlap / ex_booking_desk_overlap refused it.
_EXCLUSION_VIOLATION = "23P01"


def is_overlap(error: IntegrityError) -> bool:
    """Whether the database refused a booking because it overlaps a confirmed one."""
    return getattr(error.orig, "sqlstate", None) == _EXCLUSION_VIOLATION


async def _overlapping_bookings(
    db: AsyncSession,
    *,
    room_id: uuid.UUID | None = None,
    desk_id: uuid.UUID | None = None,
    desks_of_room_id: uuid.UUID | None = None,
    start_time: datetime,
    end_time: datetime,
    exclude_booking_id: uuid.UUID | None = None,
) -> list[Booking]:
    """Return confirmed bookings that overlap with the given time window."""
    filters = [
        Booking.status == BookingStatus.confirmed,
        Booking.start_time < end_time,
        Booking.end_time > start_time,
    ]
    if room_id is not None:
        filters.append(Booking.room_id == room_id)
    if desk_id is not None:
        filters.append(Booking.desk_id == desk_id)
    if desks_of_room_id is not None:
        desks = select(Desk.id).where(Desk.room_id == desks_of_room_id)
        filters.append(Booking.desk_id.in_(desks))
    if exclude_booking_id is not None:
        filters.append(Booking.id != exclude_booking_id)

    result = await db.execute(select(Booking).where(and_(*filters)))
    return list(result.scalars().all())


async def is_available(
    db: AsyncSession,
    *,
    room_id: uuid.UUID | None = None,
    desk_id: uuid.UUID | None = None,
    start_time: datetime,
    end_time: datetime,
    exclude_booking_id: uuid.UUID | None = None,
) -> bool:
    conflicts = await _overlapping_bookings(
        db,
        room_id=room_id,
        desk_id=desk_id,
        start_time=start_time,
        end_time=end_time,
        exclude_booking_id=exclude_booking_id,
    )
    if conflicts:
        return False
    # A room booked as a whole and a desk in it exclude each other. Whether a room is booked
    # whole or by desk can change while bookings exist (open-plan override, desks placed by the
    # floor plan), so the other kind is checked too.
    window = {
        "start_time": start_time, "end_time": end_time, "exclude_booking_id": exclude_booking_id
    }
    if room_id is not None:
        return not await _overlapping_bookings(db, desks_of_room_id=room_id, **window)
    desk = await db.get(Desk, desk_id) if desk_id is not None else None
    if desk is not None and desk.room_id is not None:
        return not await _overlapping_bookings(db, room_id=desk.room_id, **window)
    return True


class BookingConflict(ValueError):
    """One or more requested places cannot be booked. Nothing was booked."""

    def __init__(self, conflicts: list[dict]):
        self.conflicts = conflicts
        super().__init__(
            conflicts[0]["reason"]
            if len(conflicts) == 1
            else f"{len(conflicts)} of the requested places cannot be booked."
        )


async def _refusal(
    db: AsyncSession,
    *,
    room_id: uuid.UUID | None,
    desk_id: uuid.UUID | None,
    start_time: datetime,
    end_time: datetime,
) -> str | None:
    """Why this room or desk cannot be booked in the window, or None when it can."""
    if not await is_available(
        db, room_id=room_id, desk_id=desk_id, start_time=start_time, end_time=end_time
    ):
        return TAKEN

    # Großraumbüro-Regel: Direktbuchung eines open-plan-Raums ist verboten
    if room_id is not None:
        room = await db.get(Room, room_id)
        if room is None:
            return "The room does not exist."
        if room and not room.is_active:
            return "The room no longer exists in the building model."
        if room and not room.is_bookable:
            return "This room is not bookable."
        if room and room.is_open_plan:
            return "Open-plan rooms cannot be booked directly. Book a desk instead."

    # Desk muss zu einem open-plan-Raum gehören - oder (aus dem Graphen) nur am Geschoss hängen
    if desk_id is not None:
        desk = await db.get(Desk, desk_id)
        if desk is None:
            return "The desk does not exist."
        if desk and not desk.is_active:
            return "The desk no longer exists in the building model."
        if desk and not desk.is_bookable:
            return "This desk is not bookable."
        if desk and desk.room_id is not None:
            room = await db.get(Room, desk.room_id)
            if room and not room.is_open_plan:
                return "Desks can only be booked in open-plan rooms."
    return None


async def _lock_places(
    db: AsyncSession, targets: list[tuple[uuid.UUID | None, uuid.UUID | None]]
) -> None:
    """Locks the rooms and desks until the commit, so two requests for the same place cannot
    both pass the check before either inserts. A desk also locks its room: a room booked whole
    and a desk in it exclude each other. Rows in id order, so overlapping batches cannot
    deadlock. PostgreSQL row locks; SQLite (the tests) has no FOR UPDATE and ignores it."""
    desk_ids = {desk_id for _room_id, desk_id in targets if desk_id is not None}
    room_ids = {room_id for room_id, _desk_id in targets if room_id is not None}
    if desk_ids:
        rooms_of_desks = await db.execute(
            select(Desk.room_id).where(Desk.id.in_(desk_ids), Desk.room_id.is_not(None))
        )
        room_ids |= set(rooms_of_desks.scalars())
    if room_ids:
        await db.execute(
            select(Room.id).where(Room.id.in_(room_ids)).order_by(Room.id).with_for_update()
        )
    if desk_ids:
        await db.execute(
            select(Desk.id).where(Desk.id.in_(desk_ids)).order_by(Desk.id).with_for_update()
        )


async def create_bookings(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    targets: list[tuple[uuid.UUID | None, uuid.UUID | None]],
    start_time: datetime,
    end_time: datetime,
    title: str | None = None,
    notes: str | None = None,
) -> list[Booking]:
    """Books several rooms/desks for one window - all of them or none (one transaction).

    ``targets`` holds (room_id, desk_id) pairs, exactly one of each set.
    Raises BookingConflict naming every place that cannot be booked.
    """
    await _lock_places(db, targets)
    conflicts: list[dict] = []
    seen: set = set()
    for room_id, desk_id in targets:
        key = ("room", room_id) if room_id is not None else ("desk", desk_id)
        ref = {"room_id": str(room_id)} if room_id is not None else {"desk_id": str(desk_id)}
        if key in seen:
            conflicts.append({**ref, "reason": "Selected more than once."})
            continue
        seen.add(key)
        reason = await _refusal(
            db, room_id=room_id, desk_id=desk_id, start_time=start_time, end_time=end_time
        )
        if reason:
            conflicts.append({**ref, "reason": reason})
    if conflicts:
        raise BookingConflict(conflicts)

    bookings = [
        Booking(
            user_id=user_id,
            room_id=room_id,
            desk_id=desk_id,
            start_time=start_time,
            end_time=end_time,
            title=title,
            notes=notes,
        )
        for room_id, desk_id in targets
    ]
    db.add_all(bookings)
    try:
        await db.flush()
    except IntegrityError as error:
        # The checks above missed a booking the database knows: nothing is booked.
        await db.rollback()
        if is_overlap(error):
            raise BookingConflict([{"reason": TAKEN}]) from error
        raise
    for booking in bookings:
        await enqueue_booking(db, booking, BOOKING_CREATED)
    await db.commit()
    for booking in bookings:
        await db.refresh(booking)
    return bookings


async def create_booking(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    room_id: uuid.UUID | None = None,
    desk_id: uuid.UUID | None = None,
    start_time: datetime,
    end_time: datetime,
    title: str | None = None,
    notes: str | None = None,
) -> Booking:
    (booking,) = await create_bookings(
        db,
        user_id=user_id,
        targets=[(room_id, desk_id)],
        start_time=start_time,
        end_time=end_time,
        title=title,
        notes=notes,
    )
    return booking
