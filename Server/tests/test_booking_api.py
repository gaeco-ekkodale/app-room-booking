# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""/bookings: whose booking is whose, time zones and the limits of the input."""

from datetime import UTC, datetime, timedelta

import pytest

from app.config import settings
from app.models.building import Building
from app.models.level import Level
from app.models.room import Room
from app.routers import deps

# Tomorrow morning: the API refuses bookings that start in the past.
T0 = (datetime.now(UTC) + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
WINDOW = {"start_time": T0.isoformat(), "end_time": (T0 + timedelta(hours=2)).isoformat()}
ADMIN = {"resource_access": {"app-room-booking": {"roles": ["admin"]}}}


@pytest.fixture
async def room(db):
    building = Building(name="Musterhaus")
    level = Level(building=building, name="EG", ordinal=0)
    office = Room(is_bookable=True, level=level, name="Büro")
    db.add_all([building, level, office])
    await db.commit()
    return office


@pytest.fixture
def sign_in(monkeypatch):
    """Signs the next requests in as the user with this subject (and these extra claims)."""
    monkeypatch.setattr(settings, "environment", "production")
    monkeypatch.setattr(settings, "keycloak_client_id", "app-room-booking")
    headers = {"Authorization": "Bearer t"}

    def as_user(subject: str, **claims) -> dict:
        monkeypatch.setattr(
            deps, "decode_token", lambda _t: {"sub": subject, "email": f"{subject}@x.de", **claims}
        )
        return headers

    return as_user


async def _book(client, room, headers) -> dict:
    body = {"room_id": str(room.id), **WINDOW}
    response = await client.post("/bookings/", json=body, headers=headers)
    assert response.status_code == 201
    return response.json()


async def test_nobody_else_reads_changes_or_cancels_a_booking(client, room, sign_in):
    booking = await _book(client, room, sign_in("anna"))
    url = f"/bookings/{booking['id']}"

    headers = sign_in("ben")
    later = (T0 + timedelta(hours=3)).isoformat()
    responses = [
        await client.get(url, headers=headers),
        await client.patch(url, json={"title": "mine now"}, headers=headers),
        await client.patch(url, json={"end_time": later}, headers=headers),
        await client.patch(url, json={"status": "cancelled"}, headers=headers),
        await client.delete(url, headers=headers),
    ]

    assert [r.status_code for r in responses] == [403] * 5
    mine = (await client.get("/bookings/me", headers=sign_in("anna"))).json()
    assert [(b["title"], b["status"]) for b in mine] == [(None, "confirmed")]


async def test_an_admin_cancels_any_booking(client, room, sign_in):
    booking = await _book(client, room, sign_in("anna"))

    response = await client.delete(f"/bookings/{booking['id']}", headers=sign_in("chef", **ADMIN))

    assert response.status_code == 204


async def test_only_an_admin_lists_all_bookings(client, room, sign_in):
    assert (await client.get("/bookings/", headers=sign_in("anna"))).status_code == 403
    assert (await client.get("/bookings/", headers=sign_in("chef", **ADMIN))).status_code == 200


async def test_a_time_without_zone_counts_as_utc(client, room):
    # Mixed naive and zoned times used to fail with a 500 (they cannot be compared).
    naive_start = T0.replace(tzinfo=None).isoformat()

    response = await client.post(
        "/bookings/",
        json={"room_id": str(room.id), "start_time": naive_start, "end_time": WINDOW["end_time"]},
    )

    assert response.status_code == 201
    assert datetime.fromisoformat(response.json()["start_time"]).replace(tzinfo=UTC) == T0


async def test_windows_with_and_without_zone_are_compared_in_queries(client, room):
    params = {"start_time": T0.replace(tzinfo=None).isoformat(), "end_time": WINDOW["end_time"]}
    building_id = (await client.get("/buildings/")).json()[0]["id"]

    occupancy = await client.get(f"/buildings/{building_id}/occupancy", params=params)
    space = await client.get("/spaces/by-node/unknown", params=params)

    assert occupancy.status_code == 200
    assert space.status_code == 404


@pytest.mark.parametrize(
    ("field", "length"), [("title", 256), ("notes", 2001)], ids=["title", "notes"]
)
async def test_title_and_notes_have_a_limit(client, room, field, length):
    response = await client.post(
        "/bookings/", json={"room_id": str(room.id), **WINDOW, field: "x" * length}
    )

    assert response.status_code == 422
