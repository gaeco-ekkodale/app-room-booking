# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Admin settings: what is bookable per building, room and piece of furniture."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.config import settings
from app.graph.projector import GraphProjector, NodeUpserted
from app.models.building import Building
from app.routers import deps
from tests.test_graph_projection import CLS, NAME, OFFICE, UC

# Tomorrow morning: the API refuses bookings that start in the past.
T0 = (datetime.now(UTC) + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
WINDOW = {"start_time": T0.isoformat(), "end_time": (T0 + timedelta(hours=1)).isoformat()}


@pytest.fixture
async def office(db):
    projector = GraphProjector()
    for event in OFFICE:
        await projector.apply(db, event)
    building = (
        await db.execute(select(Building).where(Building.graph_node_id == "B"))
    ).scalar_one()
    return building, projector


def by_name(settings_json):
    rooms, furniture = {}, {}
    for level in settings_json["levels"]:
        for room in level["rooms"]:
            rooms[room["name"]] = room
            for item in room["furniture"]:
                furniture[item["name"]] = item
        for item in level["furniture"]:
            furniture[item["name"]] = item
    return rooms, furniture


async def occupancy(client, building):
    data = (await client.get(f"/buildings/{building.id}/occupancy", params=WINDOW)).json()
    rooms = {r["name"]: r for lv in data["levels"] for r in lv["rooms"]}
    desks = {d["name"] for lv in data["levels"] for d in lv["desks"]}
    desks |= {d["name"] for r in rooms.values() for d in r["desks"]}
    return rooms, desks


async def test_settings_list_all_furniture_with_their_state(client, office):
    building, _ = office

    response = await client.get(f"/admin/buildings/{building.id}")

    assert response.status_code == 200
    rooms, furniture = by_name(response.json())
    assert furniture["Tischkicker #2458876"]["matches_pattern"] is False
    assert furniture["Tischkicker #2458876"]["is_bookable"] is False
    # Nothing is released yet: the desk is recognised but not bookable.
    assert furniture["Tisch 1200x800 #2404339"]["matches_pattern"] is True
    assert furniture["Tisch 1200x800 #2404339"]["is_bookable"] is False
    assert rooms["1"]["bookable"] == "auto"
    assert rooms["1"]["is_bookable"] is False


async def test_users_see_nothing_before_the_release(client, office):
    building, _ = office

    offered, desks = await occupancy(client, building)

    assert offered == {}
    assert desks == set()


async def test_releasing_a_room_releases_its_desks(client, office):
    building, _ = office
    rooms, _ = by_name((await client.get(f"/admin/buildings/{building.id}")).json())

    data = (await client.patch(f"/admin/rooms/{rooms['2']['id']}", json={"bookable": "yes"})).json()

    rooms, furniture = by_name(data)
    assert furniture["Tisch 1600x1100 #2425476"]["is_bookable"] is True
    assert rooms["2"]["is_open_plan"] is True  # booked per desk now
    offered, desks = await occupancy(client, building)
    assert set(offered) == {"2"}
    assert desks == {"Tisch 1600x1100 #2425476"}


async def test_release_a_whole_storey(client, office):
    building, _ = office
    settings_json = (await client.get(f"/admin/buildings/{building.id}")).json()
    ground = next(lv for lv in settings_json["levels"] if lv["name"] == "EG")

    await client.patch(f"/admin/levels/{ground['id']}", json={"bookable": "yes"})

    offered, _ = await occupancy(client, building)
    assert set(offered) == {"1", "2"}


async def test_admin_makes_the_bistro_table_a_desk(client, office):
    building, _ = office
    _, furniture = by_name((await client.get(f"/admin/buildings/{building.id}")).json())

    await client.patch(
        f"/admin/furniture/{furniture['Bistrotisch #2446719']['id']}", json={"bookable": "yes"}
    )

    _, desks = await occupancy(client, building)
    assert "Bistrotisch #2446719" in desks


async def test_room_switched_off_disappears_for_users(client, office):
    building, _ = office
    rooms, _ = by_name((await client.get(f"/admin/buildings/{building.id}")).json())

    await client.patch(f"/admin/rooms/{rooms['1']['id']}", json={"bookable": "no"})

    offered, _ = await occupancy(client, building)
    assert "1" not in offered


async def test_automatic_release_with_exceptions(client, office):
    building, _ = office
    rooms, _ = by_name((await client.get(f"/admin/buildings/{building.id}")).json())
    await client.patch(f"/admin/rooms/{rooms['1']['id']}", json={"bookable": "no"})

    await client.patch(f"/admin/buildings/{building.id}", json={"rooms_bookable_default": True})

    offered, _ = await occupancy(client, building)
    # Everything released automatically, except what the admin locked.
    assert set(offered) == {"2", "EG.001"}
    assert offered["2"]["is_open_plan"] is True


async def test_open_plan_can_be_switched_off(client, office):
    building, _ = office
    rooms, _ = by_name((await client.get(f"/admin/buildings/{building.id}")).json())
    await client.patch(f"/admin/rooms/{rooms['2']['id']}", json={"bookable": "yes"})

    data = (await client.patch(f"/admin/rooms/{rooms['2']['id']}", json={"open_plan": "no"})).json()

    rooms_after, _ = by_name(data)
    assert rooms_after["2"]["is_open_plan"] is False
    assert rooms_after["2"]["open_plan"] == "no"


async def test_settings_survive_the_next_projection(client, db, office):
    building, projector = office
    rooms, furniture = by_name((await client.get(f"/admin/buildings/{building.id}")).json())
    await client.patch(f"/admin/rooms/{rooms['1']['id']}", json={"bookable": "no"})
    await client.patch(
        f"/admin/furniture/{furniture['Tischkicker #2458876']['id']}", json={"bookable": "yes"}
    )

    await projector.apply(db, NodeUpserted("R1", CLS["space"], {NAME: "1"}, UC))
    await projector.apply(
        db, NodeUpserted("K", CLS["furniture"], {NAME: "Tischkicker:Tischkicker:2458876"}, UC)
    )

    rooms, furniture = by_name((await client.get(f"/admin/buildings/{building.id}")).json())
    assert rooms["1"]["is_bookable"] is False
    assert furniture["Tischkicker #2458876"]["is_bookable"] is True


async def test_not_bookable_room_cannot_be_booked(client, office):
    building, _ = office
    rooms, _ = by_name((await client.get(f"/admin/buildings/{building.id}")).json())
    await client.patch(f"/admin/rooms/{rooms['1']['id']}", json={"bookable": "no"})

    response = await client.post("/bookings/", json={"room_id": rooms["1"]["id"], **WINDOW})

    assert response.status_code == 409
    assert "not bookable" in response.json()["detail"]


async def test_a_booking_cannot_be_moved_once_the_room_is_locked(client, office):
    building, _ = office
    rooms, _ = by_name((await client.get(f"/admin/buildings/{building.id}")).json())
    await client.patch(f"/admin/rooms/{rooms['1']['id']}", json={"bookable": "yes"})
    booking = (await client.post("/bookings/", json={"room_id": rooms["1"]["id"], **WINDOW})).json()
    await client.patch(f"/admin/rooms/{rooms['1']['id']}", json={"bookable": "no"})

    later = {
        key: (datetime.fromisoformat(value) + timedelta(days=30)).isoformat()
        for key, value in WINDOW.items()
    }
    response = await client.patch(f"/bookings/{booking['id']}", json=later)

    assert response.status_code == 409


async def test_a_room_created_by_hand_follows_the_release_rules(client, office):
    building, _ = office
    await client.patch(f"/admin/buildings/{building.id}", json={"rooms_bookable_default": True})
    level_id = (await client.get(f"/buildings/{building.id}/levels")).json()[0]["id"]

    room = (await client.post("/rooms/", json={"level_id": level_id, "name": "Neu"})).json()
    response = await client.post("/bookings/", json={"room_id": room["id"], **WINDOW})

    assert response.status_code == 201


async def test_admin_api_is_for_admins_only(client, office, monkeypatch):
    building, _ = office
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(deps, "decode_token", lambda _t: {"sub": "u1", "email": "u@x.de"})

    response = await client.get(
        f"/admin/buildings/{building.id}", headers={"Authorization": "Bearer t"}
    )

    assert response.status_code == 403


async def test_selection_changes_several_rooms_and_furniture_at_once(client, office):
    building, _ = office
    rooms, furniture = by_name((await client.get(f"/admin/buildings/{building.id}")).json())

    response = await client.patch(
        f"/admin/buildings/{building.id}/selection",
        json={
            "rooms": [rooms["1"]["id"], rooms["EG.001"]["id"]],
            "furniture": [furniture["Bistrotisch #2446719"]["id"]],
            "bookable": "yes",
        },
    )

    assert response.status_code == 200
    rooms, furniture = by_name(response.json())
    assert rooms["1"]["is_bookable"] and rooms["EG.001"]["is_bookable"]
    assert not rooms["2"]["is_bookable"]
    assert furniture["Bistrotisch #2446719"]["bookable"] == "yes"
    assert furniture["Bistrotisch #2446719"]["is_bookable"] is True


async def test_selection_sets_the_booking_mode_of_rooms(client, office):
    building, _ = office
    rooms, _ = by_name((await client.get(f"/admin/buildings/{building.id}")).json())

    response = await client.patch(
        f"/admin/buildings/{building.id}/selection",
        json={"rooms": [rooms["1"]["id"]], "bookable": "yes", "open_plan": "yes"},
    )

    assert by_name(response.json())[0]["1"]["is_open_plan"] is True


async def test_selection_refuses_what_is_not_in_the_building_or_says_nothing(client, office):
    building, _ = office
    rooms, furniture = by_name((await client.get(f"/admin/buildings/{building.id}")).json())
    url = f"/admin/buildings/{building.id}/selection"

    unknown = await client.patch(url, json={"rooms": [str(building.id)], "bookable": "yes"})
    empty = await client.patch(url, json={"bookable": "yes"})
    no_change = await client.patch(url, json={"rooms": [rooms["1"]["id"]]})
    mode_for_furniture = await client.patch(
        url, json={"furniture": [furniture["Bistrotisch #2446719"]["id"]], "open_plan": "yes"}
    )

    assert unknown.status_code == 404
    assert (empty.status_code, no_change.status_code, mode_for_furniture.status_code) == (
        422,
        422,
        422,
    )


async def test_the_map_learns_what_is_released(client, office):
    # The navigation reads rooms and desks directly; booking there is offered only when released.
    building, _ = office
    rooms, _ = by_name((await client.get(f"/admin/buildings/{building.id}")).json())
    room_id = rooms["2"]["id"]
    before = (await client.get(f"/rooms/{room_id}")).json()

    await client.patch(f"/admin/rooms/{room_id}", json={"bookable": "yes"})

    after = (await client.get(f"/rooms/{room_id}")).json()
    desks = (await client.get("/desks/", params={"room_id": room_id})).json()
    assert before["is_bookable"] is False
    assert after["is_bookable"] is True
    assert [d["is_bookable"] for d in desks] == [True]
