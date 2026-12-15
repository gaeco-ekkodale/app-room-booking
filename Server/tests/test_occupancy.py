# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""GET /buildings/{id}/occupancy - the table the booking app shows."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.models.booking import Booking
from app.models.building import Building
from app.models.desk import Desk
from app.models.level import Level
from app.models.room import Room
from app.models.user import User

# Tomorrow morning: the API refuses bookings that start in the past.
T0 = (datetime.now(UTC) + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
WINDOW = {"start_time": T0.isoformat(), "end_time": (T0 + timedelta(hours=2)).isoformat()}


async def _building(db):
    other = User(keycloak_subject="someone", email="o@x.de", name="Other")
    building = Building(name="HQ")
    ground = Level(building=building, name="Ebene 0", ordinal=0)
    basement = Level(building=building, name="Ebene -1", ordinal=-1)
    office = Room(is_bookable=True, level=ground, name="1", area=150.0)
    open_space = Room(is_bookable=True, level=ground, name="2", is_open_plan=True)
    gone = Room(is_bookable=True, level=ground, name="old", is_active=False)
    desk_in_room = Desk(is_bookable=True, room=open_space, level=ground, name="Tisch A")
    loose_desk = Desk(is_bookable=True, level=basement, name="Tisch B")
    db.add_all(
        [other, building, ground, basement, office, open_space, gone, desk_in_room, loose_desk]
    )
    await db.commit()
    db.add(
        Booking(
            user_id=other.id, room_id=office.id, start_time=T0, end_time=T0 + timedelta(hours=1)
        )
    )
    await db.commit()
    return building, desk_in_room


async def test_occupancy_lists_storeys_rooms_and_desks_with_their_state(client, db):
    building, _desk = await _building(db)

    response = await client.get(f"/buildings/{building.id}/occupancy", params=WINDOW)

    assert response.status_code == 200
    data = response.json()
    assert [lv["name"] for lv in data["levels"]] == ["Ebene -1", "Ebene 0"]
    basement, ground = data["levels"]
    assert [d["name"] for d in basement["desks"]] == ["Tisch B"]
    rooms = {r["name"]: r for r in ground["rooms"]}
    assert set(rooms) == {"1", "2"}  # the inactive room is not offered
    assert rooms["1"]["free"] is False  # booked by someone else in the window
    assert rooms["1"]["area"] == 150.0
    assert rooms["2"]["is_open_plan"] is True
    assert [d["name"] for d in rooms["2"]["desks"]] == ["Tisch A"]
    assert data["has_geometry"] is False


async def test_own_booking_is_marked(client, db):
    building, desk = await _building(db)
    created = await client.post(
        "/bookings/",
        json={"desk_id": str(desk.id), **WINDOW},
    )
    assert created.status_code == 201

    data = (await client.get(f"/buildings/{building.id}/occupancy", params=WINDOW)).json()

    desk_view = data["levels"][1]["rooms"][1]["desks"][0]
    assert desk_view["free"] is False
    assert desk_view["my_booking_id"] == created.json()["id"]


async def test_desks_are_listed_only_in_open_plan_rooms(client, db):
    building, _desk = await _building(db)
    office = (await db.execute(select(Room).where(Room.name == "1"))).scalar_one()
    db.add(Desk(room=office, level_id=office.level_id, name="Tisch C"))
    await db.commit()

    data = (await client.get(f"/buildings/{building.id}/occupancy", params=WINDOW)).json()

    rooms = {r["name"]: r for r in data["levels"][1]["rooms"]}
    assert rooms["1"]["desks"] == []


async def test_a_booking_in_the_past_is_refused(client, db):
    _building_, desk = await _building(db)
    start = datetime.now(UTC) - timedelta(days=1)

    response = await client.post(
        "/bookings/",
        json={
            "desk_id": str(desk.id),
            "start_time": start.isoformat(),
            "end_time": (start + timedelta(hours=1)).isoformat(),
        },
    )

    assert response.status_code == 422


async def test_empty_window_is_rejected(client, db):
    building, _desk = await _building(db)

    response = await client.get(
        f"/buildings/{building.id}/occupancy",
        params={"start_time": WINDOW["end_time"], "end_time": WINDOW["start_time"]},
    )

    assert response.status_code == 400


async def test_my_bookings_name_the_storey_of_a_desk_without_room(client, db):
    building, _desk = await _building(db)
    data = (await client.get(f"/buildings/{building.id}/occupancy", params=WINDOW)).json()
    loose_id = data["levels"][0]["desks"][0]["id"]
    await client.post("/bookings/", json={"desk_id": loose_id, **WINDOW})

    mine = (await client.get("/bookings/me")).json()

    assert mine[0]["desk_name"] == "Tisch B"
    assert mine[0]["level_name"] == "Ebene -1"
    assert mine[0]["building_name"] == "HQ"


def test_natural_order():
    from app.routers.occupancy import natural_key

    assert sorted(["10", "2", "1", "EG.001"], key=natural_key) == ["1", "2", "10", "EG.001"]


async def test_my_bookings_say_when_the_place_is_gone(client, db):
    building, desk = await _building(db)
    await client.post("/bookings/", json={"desk_id": str(desk.id), **WINDOW})

    desk.is_active = False
    await db.commit()
    mine = (await client.get("/bookings/me")).json()

    assert mine[0]["space_state"] == "removed"
    assert mine[0]["status"] == "confirmed"  # not cancelled behind the owner's back
