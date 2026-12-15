# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""The booking user behind a token, created on first sight."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.user import User
from app.routers.deps import get_current_user
from app.services.auth import Principal


async def test_first_requests_arriving_together_share_one_user(db):
    # The client sends /me and /bookings/me at once; both look the user up, find nobody and
    # create them. The slower one must use the row the faster one wrote, not fail.
    principal = Principal(subject="sub-1", email="a@b.c", name="Anna", is_admin=False)
    other = async_sessionmaker(db.bind, expire_on_commit=False)
    lookup = db.execute

    async def lookup_then_lose_the_race(*args, **kwargs):
        result = await lookup(*args, **kwargs)
        db.execute = lookup
        async with other() as session:
            session.add(User(keycloak_subject="sub-1", email="a@b.c", name="Anna"))
            await session.commit()
        return result

    db.execute = lookup_then_lose_the_race

    user = await get_current_user(principal, db)

    assert user.keycloak_subject == "sub-1"
    assert await db.scalar(select(func.count()).select_from(User)) == 1
