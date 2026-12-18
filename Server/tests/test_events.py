# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Events for other apps: space settings and bookings, through the outbox."""

import uuid
from datetime import UTC, datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.config import Settings
from app.events import outbox
from app.events.outbox import OutboxEvent, OutboxPublisher, PublishFailed
from app.graph.projector import GraphProjector, NodeDeleted
from app.models.booking import Booking
from app.models.building import Building
from tests.test_graph_projection import OFFICE, UC

# Tomorrow morning: the API refuses bookings that start in the past.
T0 = (datetime.now(UTC) + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
WINDOW = {"start_time": T0.isoformat(), "end_time": (T0 + timedelta(hours=1)).isoformat()}
# "Name" in the payload is the room or desk name - no person is named anywhere.
PERSONAL = {"UserId", "Email", "UserName", "Title", "Notes"}


@pytest.fixture
async def office(db):
    projector = GraphProjector()
    for event in OFFICE:
        await projector.apply(db, event)
    building = (
        await db.execute(select(Building).where(Building.graph_node_id == "B"))
    ).scalar_one()
    return building, projector


async def events(db, event_type=None):
    query = select(OutboxEvent).order_by(OutboxEvent.created_at)
    if event_type:
        query = query.where(OutboxEvent.event_type == event_type)
    return (await db.execute(query)).scalars().all()


async def release(client, building, room_name):
    data = (await client.get(f"/admin/buildings/{building.id}")).json()
    room = next(r for lv in data["levels"] for r in lv["rooms"] if r["name"] == room_name)
    await client.patch(f"/admin/rooms/{room['id']}", json={"bookable": "yes"})
    return room


async def test_nothing_is_announced_before_the_release(db, office):
    assert await events(db, "SpaceSettingsChanged") == []


async def test_releasing_a_room_announces_the_room_and_its_desk(client, db, office):
    building, _ = office

    await release(client, building, "2")

    changed = await events(db, "SpaceSettingsChanged")
    by_node = {e.payload["GraphNodeId"]: e.payload for e in changed}
    assert set(by_node) == {"R2", "D2"}
    assert by_node["R2"]["IsBookable"] is True
    assert by_node["R2"]["IsOpenPlan"] is True
    assert by_node["D2"]["Kind"] == "Desk"
    assert by_node["D2"]["RoomGraphNodeId"] == "R2"
    assert "RoomLongName" in by_node["D2"]
    assert by_node["D2"]["BuildingGraphNodeId"] == "B"
    assert by_node["D2"]["UseCaseId"] == UC
    assert {e.topic for e in changed} == {"ekkodale.gaeco.app-room-booking.public.spaces"}


async def test_booking_events_say_where_and_when_but_not_who(client, db, office):
    building, _ = office
    room = await release(client, building, "1")

    created = await client.post(
        "/bookings/", json={"room_id": room["id"], **WINDOW, "title": "Geheim", "notes": "privat"}
    )
    await client.delete(f"/bookings/{created.json()['id']}")
    await client.delete(f"/bookings/{created.json()['id']}")  # twice: still one event

    booked = await events(db, "BookingCreated")
    cancelled = await events(db, "BookingCancelled")
    assert len(booked) == 1 and len(cancelled) == 1
    payload = booked[0].payload
    assert payload["GraphNodeId"] == "R1"
    assert payload["StartTime"] == T0.isoformat()
    assert payload["BookingId"] == created.json()["id"]
    assert not PERSONAL & set(payload)
    assert "Geheim" not in str(payload) and "privat" not in str(payload)
    assert booked[0].topic == "ekkodale.gaeco.app-room-booking.public.bookings"
    assert cancelled[0].payload["Status"] == "cancelled"


async def test_moving_a_booking_is_announced(client, db, office):
    building, _ = office
    room = await release(client, building, "1")
    created = (await client.post("/bookings/", json={"room_id": room["id"], **WINDOW})).json()

    later = (T0 + timedelta(hours=3)).isoformat()
    end = (T0 + timedelta(hours=4)).isoformat()
    await client.patch(f"/bookings/{created['id']}", json={"start_time": later, "end_time": end})

    (changed,) = await events(db, "BookingChanged")
    assert changed.payload["StartTime"] == later


async def test_cancelling_through_patch_is_announced_as_a_cancellation(client, db, office):
    building, _ = office
    room = await release(client, building, "1")
    created = (await client.post("/bookings/", json={"room_id": room["id"], **WINDOW})).json()

    await client.patch(f"/bookings/{created['id']}", json={"title": "only the title"})
    await client.patch(f"/bookings/{created['id']}", json={"status": "cancelled"})

    assert await events(db, "BookingChanged") == []
    (cancelled,) = await events(db, "BookingCancelled")
    assert cancelled.payload["Status"] == "cancelled"


async def test_times_are_announced_in_utc(client, db, office):
    building, _ = office
    room = await release(client, building, "1")
    local = {
        k: datetime.fromisoformat(v).astimezone(timezone(timedelta(hours=1))).isoformat()
        for k, v in WINDOW.items()
    }

    await client.post("/bookings/", json={"room_id": room["id"], **local})

    (booked,) = await events(db, "BookingCreated")
    assert booked.payload["StartTime"] == T0.isoformat()


async def test_deleting_a_desk_announces_it_and_cancels_its_bookings(client, db, office):
    building, _ = office
    await release(client, building, "2")
    data = (await client.get(f"/buildings/{building.id}/occupancy", params=WINDOW)).json()
    desk_id = next(d["id"] for lv in data["levels"] for r in lv["rooms"] for d in r["desks"])
    await client.post("/bookings/", json={"desk_id": desk_id, **WINDOW})

    response = await client.delete(f"/desks/{desk_id}")

    assert response.status_code == 204
    gone = [e for e in await events(db, "SpaceSettingsChanged") if e.key == desk_id][-1]
    assert (gone.payload["IsActive"], gone.payload["IsBookable"]) == (False, False)
    (cancelled,) = await events(db, "BookingCancelled")
    assert cancelled.key == desk_id


async def test_deleted_building_announces_its_spaces_as_gone(client, db, office):
    building, projector = office
    await release(client, building, "2")

    await projector.apply(db, NodeDeleted("B"))

    gone = [
        e.payload for e in await events(db, "SpaceSettingsChanged") if not e.payload["IsBookable"]
    ]
    assert {p["GraphNodeId"] for p in gone} >= {"R2", "D2"}


class FakeProducer:
    def __init__(self, fail_after=None):
        self.sent, self.fail_after = [], fail_after

    def produce(self, topic, key, value, headers, on_delivery):
        if self.fail_after is not None and len(self.sent) >= self.fail_after:
            on_delivery("broker down", None)
            return
        self.sent.append((topic, key, dict(headers)))
        on_delivery(None, None)

    def flush(self, timeout):
        return 0


async def test_publisher_sends_in_order_and_retries_what_failed(client, db, office):
    building, _ = office
    await release(client, building, "2")  # two events: room and desk
    factory = async_sessionmaker(db.bind, expire_on_commit=False)
    config = Settings(kafka_address="x", keycloak_client_id="app-room-booking")

    first = OutboxPublisher(factory, producer=FakeProducer(fail_after=1), config=config)
    with pytest.raises(PublishFailed):
        await first.publish_pending()
    assert len(first.producer.sent) == 1

    db.expire_all()
    pending = [e for e in await events(db) if e.published_at is None]
    assert len(pending) == 1 and pending[0].attempts == 1 and pending[0].last_error

    second = OutboxPublisher(factory, producer=FakeProducer(), config=config)
    assert await second.publish_pending() == 1
    topic, _key, headers = second.producer.sent[0]
    assert headers["ce_type"] == b"SpaceSettingsChanged"
    assert headers["ce_source"] == b"app-room-booking"
    assert headers["ce_specversion"] == b"1.0"
    assert headers["content-type"] == b"application/json"
    assert headers["ce_time"].endswith(b"Z")
    db.expire_all()
    assert all(e.published_at for e in await events(db))


async def test_an_ended_booking_cannot_be_cancelled_through_patch(client, db, office):
    building, _ = office
    room = await release(client, building, "1")
    created = (await client.post("/bookings/", json={"room_id": room["id"], **WINDOW})).json()
    booking = await db.get(Booking, uuid.UUID(created["id"]))
    booking.start_time = datetime.now(UTC) - timedelta(hours=3)
    booking.end_time = datetime.now(UTC) - timedelta(hours=2)
    await db.commit()

    response = await client.patch(f"/bookings/{created['id']}", json={"status": "cancelled"})

    assert response.status_code == 409
    assert await events(db, "BookingCancelled") == []


async def test_a_commit_with_an_event_wakes_the_publisher(client, db, office):
    building, _ = office
    outbox._wake.clear()

    await release(client, building, "2")

    assert outbox._wake.is_set()


async def test_a_commit_without_an_event_does_not_wake_the_publisher(client, db, office):
    outbox._wake.clear()

    await client.get("/me")

    assert not outbox._wake.is_set()
