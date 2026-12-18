# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""POST /bookings/batch: several desks or rooms for one window, all or none."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select

from app.models.booking import Booking
from app.models.building import Building
from app.models.desk import Desk
from app.models.level import Level
from app.models.room import Room

# Tomorrow morning: the API refuses bookings that start in the past.
T0 = (datetime.now(UTC) + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
WINDOW = {"start_time": T0.isoformat(), "end_time": (T0 + timedelta(hours=2)).isoformat()}


async def _desks(db, count=3):
    building = Building(name="Musterhaus")
    level = Level(building=building, name="EG", ordinal=0)
    space = Room(is_bookable=True, level=level, name="Großraum", is_open_plan=True)
    office = Room(is_bookable=True, level=level, name="Büro")
    desks = [
        Desk(is_bookable=True, room=space, level=level, name=f"Tisch {i}") for i in range(count)
    ]
    db.add_all([building, level, space, office, *desks])
    await db.commit()
    return desks, office


async def _count(db):
    return (await db.execute(select(func.count()).select_from(Booking))).scalar_one()


async def test_a_place_that_does_not_exist_is_a_conflict(client, db):
    desks, _office = await _desks(db)
    missing = "00000000-0000-0000-0000-000000000000"

    response = await client.post(
        "/bookings/batch",
        json={"items": [{"desk_id": str(desks[0].id)}, {"desk_id": missing}], **WINDOW},
    )

    assert response.status_code == 409
    assert response.json()["detail"]["conflicts"] == [
        {"desk_id": missing, "reason": "The desk does not exist."}
    ]
    assert await _count(db) == 0


async def test_three_desks_in_one_go(client, db):
    desks, office = await _desks(db)

    response = await client.post(
        "/bookings/batch",
        json={
            "items": [{"desk_id": str(d.id)} for d in desks] + [{"room_id": str(office.id)}],
            **WINDOW,
            "title": "Team-Tag",
        },
    )

    assert response.status_code == 201
    assert len(response.json()) == 4
    assert {b["title"] for b in response.json()} == {"Team-Tag"}
    assert await _count(db) == 4


async def test_one_taken_desk_books_none(client, db):
    desks, _office = await _desks(db)
    await client.post("/bookings/", json={"desk_id": str(desks[1].id), **WINDOW})

    response = await client.post(
        "/bookings/batch", json={"items": [{"desk_id": str(d.id)} for d in desks], **WINDOW}
    )

    assert response.status_code == 409
    conflicts = response.json()["detail"]["conflicts"]
    assert conflicts == [
        {"desk_id": str(desks[1].id), "reason": "The requested time slot is not available."}
    ]
    assert await _count(db) == 1  # only the earlier single booking


async def test_same_desk_twice_is_refused(client, db):
    desks, _office = await _desks(db)

    response = await client.post(
        "/bookings/batch",
        json={"items": [{"desk_id": str(desks[0].id)}, {"desk_id": str(desks[0].id)}], **WINDOW},
    )

    assert response.status_code == 409
    assert response.json()["detail"]["conflicts"][0]["reason"] == "Selected more than once."
    assert await _count(db) == 0


async def test_empty_selection_is_invalid(client, db):
    response = await client.post("/bookings/batch", json={"items": [], **WINDOW})

    assert response.status_code == 422


async def test_single_booking_still_reports_its_reason(client, db):
    desks, office = await _desks(db)
    await client.post("/bookings/", json={"room_id": str(office.id), **WINDOW})

    response = await client.post("/bookings/", json={"room_id": str(office.id), **WINDOW})

    assert response.status_code == 409
    assert response.json()["detail"] == "The requested time slot is not available."


async def test_moving_only_the_end_before_the_start_is_refused(client, db):
    desks, _office = await _desks(db)
    booking = (await client.post("/bookings/", json={"desk_id": str(desks[0].id), **WINDOW})).json()

    response = await client.patch(
        f"/bookings/{booking['id']}", json={"end_time": (T0 - timedelta(hours=1)).isoformat()}
    )

    assert response.status_code == 422
