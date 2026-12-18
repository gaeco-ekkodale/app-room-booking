# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Booking rules: no overlaps, open-plan rooms only via desks, desks only in open-plan rooms."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.models.booking import BookingStatus
from app.models.building import Building
from app.models.desk import Desk
from app.models.level import Level
from app.models.room import Room
from app.models.user import User
from app.services.booking import create_booking, is_available

T0 = datetime(2026, 11, 2, 9, 0, tzinfo=UTC)


@pytest.fixture
async def site(db):
    user = User(keycloak_subject="sub-a", email="a@example.com", name="A")
    building = Building(name="Musterhaus")
    level = Level(building=building, name="EG", ordinal=0)
    office = Room(is_bookable=True, level=level, name="Office 1")
    open_plan = Room(is_bookable=True, level=level, name="Open Space", is_open_plan=True)
    desk = Desk(is_bookable=True, room=open_plan, name="Desk 1")
    db.add_all([user, building, level, office, open_plan, desk])
    await db.commit()
    return {"user": user, "office": office, "open_plan": open_plan, "desk": desk}


async def _book(db, site, *, room=None, desk=None, start=T0, hours=1):
    return await create_booking(
        db,
        user_id=site["user"].id,
        room_id=room.id if room else None,
        desk_id=desk.id if desk else None,
        start_time=start,
        end_time=start + timedelta(hours=hours),
    )


async def test_room_can_be_booked(db, site):
    booking = await _book(db, site, room=site["office"])

    assert booking.status == BookingStatus.confirmed
    assert booking.room_id == site["office"].id


async def test_overlapping_booking_is_rejected(db, site):
    await _book(db, site, room=site["office"], hours=2)

    with pytest.raises(ValueError, match="not available"):
        await _book(db, site, room=site["office"], start=T0 + timedelta(hours=1))


async def test_back_to_back_bookings_do_not_overlap(db, site):
    await _book(db, site, room=site["office"])

    booking = await _book(db, site, room=site["office"], start=T0 + timedelta(hours=1))

    assert booking.id is not None


async def test_cancelled_booking_frees_the_slot(db, site):
    booking = await _book(db, site, room=site["office"])
    booking.status = BookingStatus.cancelled
    await db.commit()

    assert await is_available(
        db, room_id=site["office"].id, start_time=T0, end_time=T0 + timedelta(hours=1)
    )


async def test_open_plan_room_cannot_be_booked_directly(db, site):
    with pytest.raises(ValueError, match="Open-plan"):
        await _book(db, site, room=site["open_plan"])


async def test_desk_in_open_plan_room_can_be_booked(db, site):
    booking = await _book(db, site, desk=site["desk"])

    assert booking.desk_id == site["desk"].id
    assert booking.room_id is None


async def test_desk_outside_open_plan_room_is_rejected(db, site):
    desk = Desk(is_bookable=True, room=site["office"], name="Lonely desk")
    db.add(desk)
    await db.commit()

    with pytest.raises(ValueError, match="open-plan"):
        await _book(db, site, desk=desk)


async def test_a_room_booked_whole_takes_its_desks(db, site):
    # Booked whole while it was an office; the room becomes open plan later.
    await _book(db, site, room=site["office"])
    desk = Desk(room=site["office"], name="Desk in the office")
    db.add(desk)
    await db.commit()

    assert not await is_available(
        db, desk_id=desk.id, start_time=T0, end_time=T0 + timedelta(hours=1)
    )


async def test_a_booked_desk_takes_its_room(db, site):
    await _book(db, site, desk=site["desk"])

    assert not await is_available(
        db, room_id=site["open_plan"].id, start_time=T0, end_time=T0 + timedelta(hours=1)
    )


async def test_unknown_room_is_available(db):
    assert await is_available(
        db, room_id=uuid.uuid4(), start_time=T0, end_time=T0 + timedelta(hours=1)
    )


async def test_desk_without_room_can_be_booked(db, site):
    # Desks from the graph often hang on their storey only.
    desk = Desk(
        is_bookable=True, level=site["office"].level, name="Tisch 1200x800 #1", graph_node_id="D1"
    )
    db.add(desk)
    await db.commit()

    booking = await _book(db, site, desk=desk)

    assert booking.desk_id == desk.id


async def test_room_that_left_the_graph_cannot_be_booked(db, site):
    site["office"].is_active = False
    await db.commit()

    with pytest.raises(ValueError, match="no longer exists"):
        await _book(db, site, room=site["office"])


async def test_desk_that_left_the_graph_cannot_be_booked(db, site):
    site["desk"].is_active = False
    await db.commit()

    with pytest.raises(ValueError, match="no longer exists"):
        await _book(db, site, desk=site["desk"])
