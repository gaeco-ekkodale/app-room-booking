# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""GET /spaces/by-node/{node_id} - the node viewer in the InstanceService."""

from datetime import UTC, datetime, timedelta

from app.models.booking import Booking
from app.models.building import Building
from app.models.desk import Desk
from app.models.level import Level
from app.models.room import Room
from app.models.user import User

T0 = (datetime.now(UTC) + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
WINDOW = {"start_time": T0.isoformat(), "end_time": (T0 + timedelta(hours=2)).isoformat()}


async def _building(db):
    other = User(keycloak_subject="someone", email="o@x.de", name="Other")
    building = Building(name="Musterhaus")
    ground = Level(building=building, name="EG", ordinal=0)
    office = Room(
        is_bookable=True, level=ground, name="8", long_name="Meeting", graph_node_id="n-office"
    )
    open_space = Room(
        is_bookable=True,
        level=ground,
        name="1",
        long_name="Großraum",
        is_open_plan=True,
        graph_node_id="n-open",
    )
    desk = Desk(
        is_bookable=True, room=open_space, level=ground, name="Tisch A", graph_node_id="n-desk"
    )
    locked = Desk(
        room=open_space,
        level=ground,
        name="Tisch B",
        bookable_override=False,
        graph_node_id="n-locked",
    )
    sofa = Desk(
        room=open_space, level=ground, name="Sofa", matches_pattern=False, graph_node_id="n-sofa"
    )
    loose = Desk(is_bookable=True, level=ground, name="Tisch C", graph_node_id="n-loose")
    db.add_all([other, building, ground, office, open_space, desk, locked, sofa, loose])
    await db.commit()
    return other, office, desk


async def test_a_desk_with_its_room_storey_and_building(client, db):
    await _building(db)

    response = await client.get("/spaces/by-node/n-desk")

    assert response.status_code == 200
    data = response.json()
    assert data["kind"] == "desk"
    assert (data["name"], data["room_name"], data["room_long_name"]) == ("Tisch A", "1", "Großraum")
    assert (data["level_name"], data["building_name"]) == ("EG", "Musterhaus")
    assert data["bookable"] is True
    assert data["reason"] is None
    assert data["free"] is None  # no window, no status


async def test_free_busy_and_own_booking_in_the_window(client, db):
    other, office, desk = await _building(db)
    db.add(
        Booking(
            user_id=other.id, room_id=office.id, start_time=T0, end_time=T0 + timedelta(hours=1)
        )
    )
    await db.commit()

    room = (await client.get("/spaces/by-node/n-office", params=WINDOW)).json()
    assert (room["kind"], room["bookable"], room["free"]) == ("room", True, False)
    assert room["my_booking_id"] is None  # someone else's booking, no name

    created = await client.post("/bookings/", json={"desk_id": str(desk.id), **WINDOW})
    assert created.status_code == 201
    mine = (await client.get("/spaces/by-node/n-desk", params=WINDOW)).json()
    assert mine["free"] is False
    assert mine["my_booking_id"] == created.json()["id"]


async def test_reasons_why_a_place_cannot_be_booked(client, db):
    await _building(db)

    reasons = {
        node: (await client.get(f"/spaces/by-node/{node}")).json()
        for node in ["n-open", "n-locked", "n-sofa"]
    }

    assert reasons["n-open"]["reason"] == "open_plan"
    assert reasons["n-locked"]["reason"] == "not_released"
    assert reasons["n-sofa"]["reason"] == "not_desk"
    assert not any(r["bookable"] for r in reasons.values())


async def test_a_desk_on_its_storey_and_a_desk_in_a_room_booked_whole(client, db):
    _other, office, _desk = await _building(db)
    db.add(
        Desk(
            is_bookable=True,
            room=office,
            level_id=office.level_id,
            name="Tisch D",
            graph_node_id="n-in-office",
        )
    )
    await db.commit()

    loose = (await client.get("/spaces/by-node/n-loose")).json()
    in_office = (await client.get("/spaces/by-node/n-in-office")).json()

    assert (loose["bookable"], loose["room_id"], loose["level_name"]) == (True, None, "EG")
    assert in_office["reason"] == "whole_room"


async def test_removed_places_and_unknown_nodes(client, db):
    _other, office, _desk = await _building(db)
    office.is_active = False
    await db.commit()

    assert (await client.get("/spaces/by-node/n-office")).json()["reason"] == "removed"
    assert (await client.get("/spaces/by-node/n-nothing")).status_code == 404


async def test_the_window_must_be_complete_and_ordered(client, db):
    await _building(db)

    half = await client.get("/spaces/by-node/n-desk", params={"start_time": T0.isoformat()})
    backwards = await client.get(
        "/spaces/by-node/n-desk",
        params={"start_time": WINDOW["end_time"], "end_time": WINDOW["start_time"]},
    )

    assert half.status_code == 400
    assert backwards.status_code == 400
