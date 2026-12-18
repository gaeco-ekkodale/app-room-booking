# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""The state topics of the v3 contract: messages, chunks, the merged graph across use cases."""

import json

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.graph.ifc_models import IfcFileReader
from app.graph.models import GraphNode, GraphRelation, StateCheckpoint
from app.graph.state import NodeEntry, RelationEntry, StateStore, state_topic, take
from app.graph.usecases import UseCaseReader, UseCases
from app.models.building import Building
from app.models.room import Room
from tests.test_graph_projection import AGG, CLS, LINK, NAME

UC1 = "5625a02b-b2a1-43e0-91ca-8c3206e6b0ee"
UC2 = "0b8f6d0e-1f7a-4a7e-9a55-3c1e0f9b44aa"
IBPDI_NAME = "https://ibpdi.org/ontology/2.0/Building/Name"


def node_state(classification, values=None, status="Active"):
    return json.dumps(
        {
            "Classification": classification,
            "Version": 1,
            "Status": status,
            "Values": values or {},
            "CausedBy": "c",
        }
    ).encode()


def node_message(chunk, node_id, kind, values=None, status="Active"):
    body = json.loads(node_state(CLS[kind], values, status))
    body["NodeId"] = node_id
    take(chunk, f"node/{node_id}", "NodeUpserted", json.dumps(body).encode())


def relation_message(chunk, subject, predicate, obj):
    from urllib.parse import quote

    key = f"rel/{quote(subject, safe='')}/{quote(predicate, safe='')}/{quote(obj, safe='')}"
    body = {
        "Subject": subject,
        "Predicate": predicate,
        "Object": obj,
        "Version": 1,
        "CausedBy": "c",
    }
    take(chunk, key, "RelationUpserted", json.dumps(body).encode())


def office_chunk(values_of_room=None):
    chunk = {}
    node_message(chunk, "B", "ibpdi", {IBPDI_NAME: "Musterhaus"})
    node_message(chunk, "H", "building", {NAME: "Musterhaus"})
    node_message(chunk, "S0", "storey", {NAME: "EG"})
    node_message(chunk, "R1", "space", values_of_room or {NAME: "1"})
    node_message(chunk, "W", "wall", {NAME: "Wand"})
    relation_message(chunk, "B", LINK, "H")
    relation_message(chunk, "H", AGG, "S0")
    relation_message(chunk, "S0", AGG, "R1")
    relation_message(chunk, "S0", "https://example.org/unrelated", "W")
    return chunk


@pytest.fixture
def factory(db):
    return async_sessionmaker(db.bind, expire_on_commit=False)


async def start(store, use_case, generation=1):
    topic = state_topic(use_case)
    await store.begin_rebuild(use_case, topic, 0, "topic-id")
    return topic


async def rooms(db):
    db.expire_all()
    result = await db.execute(select(Room).where(Room.is_active.is_(True)))
    return {r.graph_node_id: r for r in result.scalars()}


def test_take_reads_the_contract():
    chunk = {}
    take(chunk, "node/a%2Fb", "NodeUpserted", node_state(CLS["space"], {NAME: "1"}))
    take(chunk, "rel/s/p%3A1/o", "RelationUpserted", b"{}")
    take(chunk, "batch/x", "BatchApplied", b"{}")
    take(chunk, "node/gone", "NodeUpserted", None)

    assert chunk["node/a%2Fb"] == NodeEntry("a/b", CLS["space"], True, {NAME: "1"})
    assert chunk["rel/s/p%3A1/o"] == RelationEntry("s", "p:1", "o")
    assert chunk["node/gone"] is None
    assert "batch/x" not in chunk


@pytest.mark.parametrize(
    ("key", "ce_type", "value"),
    [
        ("node/a", "NodeUpserted", b'{"Status": "Active"}'),
        ("node/a", "NodeUpserted", b'{"NodeId": "b", "Classification": "c", "Status": "Active"}'),
        ("rel/s/p/o", "NodeUpserted", b"{}"),
        ("node/a", "NodeUpserted", b"[]"),
    ],
)
def test_take_refuses_what_breaks_the_contract(key, ce_type, value):
    with pytest.raises(ValueError):
        take({}, key, ce_type, value)


def test_take_skips_unknown_types():
    chunk = {}
    take(chunk, "node/a", "SomethingNewer", b"{}")
    assert chunk == {}


async def test_a_chunk_builds_the_bookable_building(db, factory):
    store = StateStore(factory)
    topic = await start(store, UC1)

    await store.save(UC1, topic, office_chunk(), 0, 10, 1)

    assert set(await rooms(db)) == {"R1"}
    # Walls and their relations are not kept.
    assert await db.get(GraphNode, "W") is None
    assert (await db.execute(select(GraphRelation))).scalars().all().__len__() == 3
    assert (await db.get(StateCheckpoint, topic)).next_offset == 10


async def test_a_moved_position_rolls_the_chunk_back(db, factory):
    from app.graph.state import PositionMoved

    store = StateStore(factory)
    topic = await start(store, UC1)

    with pytest.raises(PositionMoved):
        await store.save(UC1, topic, office_chunk(), 5, 10, 1)

    assert await rooms(db) == {}


async def test_a_node_two_use_cases_show_keeps_the_values_of_both(db, factory):
    store = StateStore(factory)
    t1, t2 = await start(store, UC1), await start(store, UC2)
    area = "https://identifier.buildingsmart.org/uri/buildingsmart/ifc/4.3/prop/NetFloorArea"
    await store.save(UC1, t1, office_chunk({NAME: "1"}), 0, 10, 1)
    await store.save(UC2, t2, office_chunk({area: "21.5"}), 0, 10, 1)

    room = (await rooms(db))["R1"]
    assert (room.name, room.area) == ("1", 21.5)

    # Archived in one use case: the other still shows it.
    chunk = {}
    node_message(chunk, "R1", "space", {NAME: "1"}, status="Archived")
    await store.save(UC1, t1, chunk, 10, 11, 1)
    assert "R1" in await rooms(db)

    await store.forget(UC2)
    assert "R1" not in await rooms(db)


async def test_a_hidden_use_case_leaves_the_merged_graph_until_it_is_shown(db, factory):
    store = StateStore(factory)
    t1, t2 = await start(store, UC1), await start(store, UC2)
    area = "https://identifier.buildingsmart.org/uri/buildingsmart/ifc/4.3/prop/NetFloorArea"
    await store.save(UC1, t1, office_chunk({NAME: "1"}), 0, 10, 1)
    await store.save(UC2, t2, office_chunk({area: "21.5"}), 0, 10, 1)

    assert await store.set_hidden(UC2, True)
    assert not await store.set_hidden(UC2, True)
    room = (await rooms(db))["R1"]
    assert (room.name, room.area) == ("1", None)

    # A chunk of the visible use case does not bring the hidden values back.
    await store.save(UC1, t1, office_chunk({NAME: "1a"}), 10, 20, 1)
    room = (await rooms(db))["R1"]
    assert (room.name, room.area) == ("1a", None)

    await store.set_hidden(UC1, True)
    assert await rooms(db) == {}

    await store.set_hidden(UC2, False)
    assert (await rooms(db))["R1"].area == 21.5


async def test_a_tombstone_takes_the_room_out(db, factory):
    store = StateStore(factory)
    topic = await start(store, UC1)
    await store.save(UC1, topic, office_chunk(), 0, 10, 1)

    await store.save(UC1, topic, {"node/R1": None}, 10, 11, 1)

    assert await rooms(db) == {}


async def test_the_sweep_ends_a_rebuild_with_what_the_topic_still_holds(db, factory):
    store = StateStore(factory)
    topic = await start(store, UC1)
    await store.save(UC1, topic, office_chunk(), 0, 10, 1)
    await store.sweep(UC1, topic, 1)

    generation = await store.begin_rebuild(UC1, topic, 10, "topic-id")
    chunk = office_chunk()
    del chunk["node/R1"]
    await store.save(UC1, topic, chunk, 10, 20, generation)
    assert "R1" in await rooms(db)  # the old rows stay until the end of the topic

    await store.sweep(UC1, topic, generation)

    assert "R1" not in await rooms(db)
    building = (await db.execute(select(Building))).scalars().one()
    assert building.graph_node_id == "B" and building.is_active


async def test_use_case_reader_follows_the_topic():
    use_cases = UseCases()
    started, stopped = [], []
    use_cases.upserted.append(started.append)
    use_cases.deleted.append(stopped.append)
    reader = UseCaseReader(use_cases)

    await reader.apply(UC1, "UseCaseUpserted", json.dumps({"UseCaseId": UC1, "Name": "A"}).encode())
    await reader.apply(UC1, "UseCaseUpserted", json.dumps({"Name": "A2"}).encode())
    await reader.apply("not-a-guid", "UseCaseUpserted", None)
    await reader.apply(UC1, "UseCaseDeleted", None)

    assert started == [UC1] and stopped == [UC1]
    with pytest.raises(ValueError):
        await reader.apply(UC1, "UseCaseUpserted", json.dumps({"UseCaseId": UC2}).encode())


class FakeFiles:
    def __init__(self, known=()):
        self.published, self.withdrawn, self._known = [], [], set(known)

    async def on_published(self, event):
        self.published.append(event)

    async def on_withdrawn(self, source_id):
        self.withdrawn.append(source_id)

    async def known(self):
        return self._known

    async def report(self):
        pass


UPLOAD = "5d0b3c6e-2b8f-4a55-9d1e-0c3f4f1e9a77"
OLD_UPLOAD = "11111111-2b8f-4a55-9d1e-0c3f4f1e9a77"


def file_body(**values):
    return json.dumps(
        {
            "ImportSourceId": UPLOAD,
            "UseCaseId": UC1,
            "BuildingNodeId": "B",
            "Name": "musterhaus.ifc",
            "Bucket": "ifc-files",
            "ObjectKey": "k",
            "Etag": "e",
            "ContentType": "application/x-step",
            **values,
        }
    ).encode()


async def test_ifc_file_reader_withdraws_what_the_topic_no_longer_holds():
    files = FakeFiles(known={UPLOAD, OLD_UPLOAD})
    reader = IfcFileReader(files)
    await reader.on_read_started()

    await reader.apply(UPLOAD, "IfcFileUpserted", file_body())
    await reader.on_caught_up()

    assert [e["ImportSourceId"] for e in files.published] == [UPLOAD]
    assert files.withdrawn == [OLD_UPLOAD]


async def test_ifc_file_reader_takes_files_of_every_use_case():
    # The model of a building in this app's use case may have been uploaded through another.
    files = FakeFiles()
    reader = IfcFileReader(files)

    await reader.apply(UPLOAD, "IfcFileUpserted", file_body(UseCaseId=UC2))

    assert [e["UseCaseId"] for e in files.published] == [UC2]


async def test_ifc_file_reader_keeps_the_floor_plans_of_an_empty_topic():
    files = FakeFiles(known={UPLOAD})
    reader = IfcFileReader(files)
    await reader.on_read_started()

    await reader.on_caught_up()

    assert files.withdrawn == []


async def test_ifc_file_reader_takes_a_tombstone_as_withdrawn():
    files = FakeFiles()
    reader = IfcFileReader(files)

    await reader.apply(UPLOAD, "IfcFileDeleted", None)

    assert files.withdrawn == [UPLOAD]
