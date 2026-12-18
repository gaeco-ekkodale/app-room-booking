# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""The use cases assigned in PlatformConfig: the state topics the broker shows this app."""

import asyncio
from types import SimpleNamespace

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.graph.assigned import AssignedUseCases, parse_state_topic
from app.graph.state import GraphStateReader, StateStore, state_topic
from app.graph.usecases import UseCases
from app.main import app
from tests.test_state_reader import UC1, UC2, office_chunk, rooms, start


@pytest.fixture
def factory(db):
    return async_sessionmaker(db.bind, expire_on_commit=False)


def broker(*names):
    calls = []

    def topics():
        calls.append(1)
        return list(names)

    return topics, calls


async def test_the_assigned_use_cases_are_the_visible_state_topics():
    topics, calls = broker(
        f"ekkodale.gaeco.graph.public.{UC1.upper()}.current",
        f"ekkodale.gaeco.graph.public.{UC2}.history",
        "ekkodale.gaeco.graph.public.not-a-guid.current",
        "ekkodale.gaeco.app-room-booking.public.spaces",
    )
    assigned = AssignedUseCases(topics)

    assert await assigned.get() == {UC1}
    assert await assigned.get() == {UC1}
    assert len(calls) == 1  # kept for a few seconds

    assigned._at -= AssignedUseCases.TTL_S + 1
    await assigned.get()
    assert len(calls) == 2
    assert parse_state_topic("ekkodale.gaeco.core-use-case.public.usecases") is None


async def until(condition):
    for _ in range(500):
        if condition():
            return
        await asyncio.sleep(0.01)


def reader_of(factory, use_cases, *visible):
    topics, _calls = broker(*map(state_topic, visible))
    reader = GraphStateReader(
        factory, use_cases, store=StateStore(factory), assigned=AssignedUseCases(topics)
    )
    read = []

    async def fake_read(use_case_id):
        read.append(use_case_id)
        await asyncio.Event().wait()

    reader.read = fake_read
    return reader, read


async def test_a_use_case_not_assigned_is_not_read_and_hidden_with_its_rows(db, factory):
    reader, read = reader_of(factory, UseCases(), UC2)
    topic = await start(reader.store, UC1)
    await reader.store.save(UC1, topic, office_chunk(), 0, 10, 1)
    assert await rooms(db)

    await reader._follow(UC1)

    assert read == []
    assert await rooms(db) == {}
    checkpoint = await reader.store.checkpoint(topic)
    assert checkpoint.hidden and checkpoint.next_offset == 10
    assert await reader.store.has_data(UC1)


async def test_a_use_case_assigned_again_is_shown_before_it_is_read_on(db, factory):
    reader, read = reader_of(factory, UseCases(), UC1)
    topic = await start(reader.store, UC1)
    await reader.store.save(UC1, topic, office_chunk(), 0, 10, 1)
    await reader.store.set_hidden(UC1, True)
    assert await rooms(db) == {}

    task = asyncio.create_task(reader._follow(UC1))
    await until(lambda: read)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)

    assert read == [UC1]
    assert set(await rooms(db)) == {"R1"}
    checkpoint = await reader.store.checkpoint(topic)
    assert not checkpoint.hidden and checkpoint.next_offset == 10


async def test_a_deleted_use_case_loses_its_hidden_rows(db, factory):
    store = StateStore(factory)
    topic = await start(store, UC1)
    await store.save(UC1, topic, office_chunk(), 0, 10, 1)
    await store.set_hidden(UC1, True)

    await store.forget(UC1)

    assert not await store.has_data(UC1)
    assert await store.checkpoint(topic) is None


async def test_asking_starts_the_readers_of_use_cases_assigned_since(factory):
    use_cases = UseCases()
    use_cases.put(UC1, "Building")
    use_cases.put(UC2, "Portfolio")
    reader, read = reader_of(factory, use_cases, UC1)

    assert await reader.sync() == {UC1}
    await until(lambda: read)

    assert read == [UC1]
    for task in reader._tasks.values():
        task.cancel()
    await asyncio.gather(*reader._tasks.values(), return_exceptions=True)


async def test_the_api_lists_the_assigned_use_cases_by_name(client):
    async def sync():
        return frozenset({UC1, UC2})

    app.state.graph_state = SimpleNamespace(
        sync=sync, use_cases=SimpleNamespace(names={UC1: "Building", UC2: "asset"})
    )
    try:
        response = await client.get("/use-cases/assigned")
    finally:
        app.state.graph_state = None

    assert response.status_code == 200
    assert response.json() == {
        "graph": True,
        "use_cases": [{"id": UC2, "name": "asset"}, {"id": UC1, "name": "Building"}],
    }
    assert (await client.get("/use-cases/assigned")).json() == {"graph": False, "use_cases": []}
