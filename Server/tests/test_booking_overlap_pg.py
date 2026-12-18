# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Overlapping bookings against PostgreSQL: the row locks and the exclusion constraints.

Needs an empty PostgreSQL database in ROOMBOOKING_TEST_POSTGRES_URL (it is migrated to head and
emptied after each test); skipped without one, as in CI. Locally, for example:

    docker run -d --name roombooking-test-pg -e POSTGRES_PASSWORD=test -p 5499:5432 postgres:18
    ROOMBOOKING_TEST_POSTGRES_URL=postgresql+asyncpg://postgres:test@localhost:5499/postgres \
        python -m pytest -m integration
"""

import asyncio
import os
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models.booking import Booking, BookingStatus
from app.models.building import Building
from app.models.level import Level
from app.models.room import Room
from app.models.user import User
from app.services import booking as booking_service
from app.services.booking import BookingConflict, create_booking, is_overlap

URL = os.environ.get("ROOMBOOKING_TEST_POSTGRES_URL", "")
pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not URL, reason="ROOMBOOKING_TEST_POSTGRES_URL is not set"),
]

T0 = datetime(2030, 1, 7, 9, 0, tzinfo=UTC)
HOUR = timedelta(hours=1)


@pytest.fixture(scope="module")
def migrated():
    """The schema a deployment gets: alembic upgrade head, as entrypoint.sh runs it."""
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=Path(__file__).resolve().parent.parent,
        env={**os.environ, "DATABASE_URL": URL},
        check=True,
    )


@pytest.fixture
async def sessions(migrated):
    engine = create_async_engine(URL)
    yield async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.execute(text("TRUNCATE users, buildings, outbox_events CASCADE"))
    await engine.dispose()


@pytest.fixture
async def place(sessions):
    async with sessions() as db:
        user = User(keycloak_subject="sub-a", email="a@example.com", name="A")
        building = Building(name="Musterhaus")
        level = Level(building=building, name="EG", ordinal=0)
        room = Room(is_bookable=True, level=level, name="Büro")
        db.add_all([user, building, level, room])
        await db.commit()
        return user.id, room.id


async def _insert(sessions, user_id, room_id, start, end, status=BookingStatus.confirmed):
    async with sessions() as db:
        db.add(
            Booking(user_id=user_id, room_id=room_id, start_time=start, end_time=end, status=status)
        )
        await db.commit()


async def test_the_database_refuses_an_overlapping_booking(sessions, place):
    user_id, room_id = place
    await _insert(sessions, user_id, room_id, T0, T0 + 2 * HOUR)

    with pytest.raises(IntegrityError) as refused:
        await _insert(sessions, user_id, room_id, T0 + HOUR, T0 + 3 * HOUR)

    assert is_overlap(refused.value)


async def test_back_to_back_and_cancelled_bookings_do_not_overlap(sessions, place):
    user_id, room_id = place
    await _insert(sessions, user_id, room_id, T0, T0 + HOUR)

    await _insert(sessions, user_id, room_id, T0 + HOUR, T0 + 2 * HOUR)
    await _insert(sessions, user_id, room_id, T0, T0 + HOUR, BookingStatus.cancelled)


async def test_a_check_that_misses_a_booking_still_books_nothing(sessions, place, monkeypatch):
    user_id, room_id = place
    await _insert(sessions, user_id, room_id, T0, T0 + 2 * HOUR)

    async def no_refusal(*_args, **_kwargs):
        return None

    monkeypatch.setattr(booking_service, "_refusal", no_refusal)
    async with sessions() as db:
        with pytest.raises(BookingConflict):
            await create_booking(
                db, user_id=user_id, room_id=room_id, start_time=T0 + HOUR, end_time=T0 + 3 * HOUR
            )


async def test_parallel_requests_for_one_room_book_it_once(sessions, place):
    user_id, room_id = place

    async def attempt() -> bool:
        async with sessions() as db:
            try:
                await create_booking(
                    db, user_id=user_id, room_id=room_id, start_time=T0, end_time=T0 + HOUR
                )
            except BookingConflict:
                return False
            return True

    assert sorted(await asyncio.gather(*(attempt() for _ in range(5)))) == [False] * 4 + [True]
