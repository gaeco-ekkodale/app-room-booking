# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Floor plans: address coordinates, IFC model events, and shapes on rooms and desks."""

import asyncio
import time

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.graph.ifc_models import (
    FAILED,
    READY,
    SUPERSEDED,
    WAITING,
    IfcModelService,
)
from app.graph.models import IfcModel
from app.graph.projector import GraphProjector, NodeUpserted, RelationChanged
from app.models.building import Building
from app.models.desk import Desk
from app.models.room import Room
from app.progress import ProgressBoard

IFC = "https://identifier.buildingsmart.org/uri/buildingsmart/ifc/4.3"
IBPDI = "https://ibpdi.org/ontology/2.0"


def square(x0, y0, size=1.0):
    return {
        "type": "Polygon",
        "coordinates": [
            [[x0, y0], [x0 + size, y0], [x0 + size, y0 + size], [x0, y0 + size], [x0, y0]]
        ],
    }


def graph():
    """IBPDI building with address, one storey, two spaces, two desks on the storey."""
    rel = lambda s, p, o, _sk, _ok: RelationChanged(s, p, o)  # noqa: E731
    agg = "https://gaeco.ekkodale.com/ontology/aggregates"
    contains = "https://gaeco.ekkodale.com/ontology/containsElement"
    return [
        NodeUpserted("B", f"{IBPDI}/Building", {f"{IBPDI}/Building/Name": "Musterhaus"}),
        NodeUpserted(
            "A",
            f"{IBPDI}/Address",
            {
                f"{IBPDI}/Address/StreetName": "Lindenallee",
                f"{IBPDI}/Address/HouseNumber": "5",
                f"{IBPDI}/Address/City": "Musterstadt",
                f"{IBPDI}/Address/DeprecatedLatitude": "50.1234",
                f"{IBPDI}/Address/DeprecatedLongitude": "8.5678",
            },
        ),
        NodeUpserted("I", f"{IFC}/class/IfcBuilding", {}),
        NodeUpserted(
            "S",
            f"{IFC}/class/IfcBuildingStorey",
            {f"{IFC}/prop/GlobalId": "gS", f"{IFC}/prop/Name": "EG"},
        ),
        NodeUpserted(
            "R1", f"{IFC}/class/IfcSpace", {f"{IFC}/prop/GlobalId": "g1", f"{IFC}/prop/Name": "1"}
        ),
        NodeUpserted(
            "R2", f"{IFC}/class/IfcSpace", {f"{IFC}/prop/GlobalId": "g2", f"{IFC}/prop/Name": "2"}
        ),
        NodeUpserted(
            "D1",
            f"{IFC}/class/IfcFurniture",
            {f"{IFC}/prop/GlobalId": "gd1", f"{IFC}/prop/Name": "Tisch:Tisch:1"},
        ),
        NodeUpserted(
            "D2",
            f"{IFC}/class/IfcFurniture",
            {f"{IFC}/prop/GlobalId": "gd2", f"{IFC}/prop/Name": "Tisch:Tisch:2"},
        ),
        rel("A", f"{IBPDI}/addressHasBuilding", "B", f"{IBPDI}/Address", f"{IBPDI}/Building"),
        rel(
            "B",
            "http://gaeco.example.org/links#BuildingHasIfcBuilding",
            "I",
            f"{IBPDI}/Building",
            f"{IFC}/class/IfcBuilding",
        ),
        rel("I", agg, "S", f"{IFC}/class/IfcBuilding", f"{IFC}/class/IfcBuildingStorey"),
        rel("S", agg, "R1", f"{IFC}/class/IfcBuildingStorey", f"{IFC}/class/IfcSpace"),
        rel("S", agg, "R2", f"{IFC}/class/IfcBuildingStorey", f"{IFC}/class/IfcSpace"),
        rel("S", contains, "D1", f"{IFC}/class/IfcBuildingStorey", f"{IFC}/class/IfcFurniture"),
        rel("S", contains, "D2", f"{IFC}/class/IfcBuildingStorey", f"{IFC}/class/IfcFurniture"),
    ]


IMDF = {
    "level": {"features": [{"id": "gS", "geometry": square(0, 0, 4)}]},
    "unit": {
        "features": [
            {
                "id": "g1",
                "geometry": square(0, 0, 2),
                "properties": {"name": {"und": "Großraum"}, "alt_name": {"und": "1"}},
            },
            {"id": "g2", "geometry": square(2, 0, 2)},
        ]
    },
    "fixture": {
        "features": [
            {
                "id": "gd1",
                "geometry": square(2.5, 0.5, 0.2),
                "properties": {"display_point": {"type": "Point", "coordinates": [2.6, 0.6]}},
            },
            {
                "id": "gd2",
                "geometry": square(9, 9, 0.2),
                "properties": {"display_point": {"type": "Point", "coordinates": [9.1, 9.1]}},
            },
        ]
    },
}


async def project(db, events=None):
    projector = GraphProjector()
    for event in events or graph():
        await projector.apply(db, event)
    building = (
        await db.execute(select(Building).where(Building.graph_node_id == "B"))
    ).scalar_one()
    building.rooms_bookable_default = True  # released, as an admin would
    await db.commit()
    return projector


class FakeStore:
    def __init__(self):
        self.reads = []

    def read(self, bucket, key):
        self.reads.append((bucket, key))
        return b"IFC"


@pytest.fixture
def factory(db):
    return async_sessionmaker(db.bind, expire_on_commit=False)


def published(source="up-1", building="B"):
    return {
        "ImportSourceId": source,
        "BuildingNodeId": building,
        "UseCaseId": "uc",
        "Name": "musterhaus.ifc",
        "Bucket": "ifc-files",
        "ObjectKey": f"uc/{building}/{source}/v1.ifc",
    }


async def test_address_gives_the_building_its_place(db):
    await project(db)

    building = (
        await db.execute(select(Building).where(Building.graph_node_id == "B"))
    ).scalar_one()
    assert building.address == "Lindenallee 5, Musterstadt"
    assert (building.lat, building.lon) == (50.1234, 8.5678)


async def test_model_is_converted_with_the_address_coordinates_and_linked(db, factory):
    await project(db)
    seen = {}

    def converter(content, lat, lon):
        seen["args"] = (content, lat, lon)
        return IMDF

    service = IfcModelService(factory, store=FakeStore(), converter=converter)
    await service.on_published(published())

    assert seen["args"] == (b"IFC", 50.1234, 8.5678)
    db.expire_all()
    building = (
        await db.execute(select(Building).where(Building.graph_node_id == "B"))
    ).scalar_one()
    assert building.geometry_status == READY
    assert building.imdf_source_id == "up-1"
    rooms = {r.global_id: r for r in (await db.execute(select(Room))).scalars()}
    assert rooms["g1"].geometry == square(0, 0, 2)
    # The graph has the number only; the floor plan brings the room name (LongName).
    assert (rooms["g1"].name, rooms["g1"].long_name) == ("1", "Großraum")
    desks = {d.global_id: d for d in (await db.execute(select(Desk))).scalars()}
    # gd1 lies inside room 2 -> placed there; room 2 is now booked per desk.
    assert desks["gd1"].room_id == rooms["g2"].id
    assert rooms["g2"].is_open_plan
    # gd2 lies outside every room -> stays on the storey.
    assert desks["gd2"].room_id is None


async def test_placement_survives_the_next_projection(db, factory):
    projector = await project(db)
    await IfcModelService(factory, store=FakeStore(), converter=lambda *_: IMDF).on_published(
        published()
    )

    space = f"{IFC}/class/IfcSpace"
    await projector.apply(
        db, NodeUpserted("R2", space, {f"{IFC}/prop/GlobalId": "g2", f"{IFC}/prop/Name": "2.01"})
    )

    await projector.apply(
        db, NodeUpserted("R1", space, {f"{IFC}/prop/GlobalId": "g1", f"{IFC}/prop/Name": "1"})
    )

    db.expire_all()
    desk = (await db.execute(select(Desk).where(Desk.global_id == "gd1"))).scalar_one()
    room = (await db.execute(select(Room).where(Room.global_id == "g2"))).scalar_one()
    assert desk.room_id == room.id
    assert room.is_open_plan
    # The graph still has no LongName: the floor plan's stays.
    room1 = (await db.execute(select(Room).where(Room.global_id == "g1"))).scalar_one()
    assert room1.long_name == "Großraum"


async def test_model_waits_for_its_building(db, factory):
    progress = ProgressBoard()
    service = IfcModelService(
        factory, store=FakeStore(), converter=lambda *_: IMDF, progress=progress
    )

    await service.on_published(published())
    assert (await db.get(IfcModel, "up-1")).status == WAITING
    # A building this app does not show (yet) keeps no snackbar open.
    assert progress.streams["floorPlans"].pending == 0

    await project(db)
    await service.retry_waiting()

    db.expire_all()
    assert (await db.get(IfcModel, "up-1")).status == READY
    assert progress.streams["floorPlans"].applied == 1


def slow_converter(calls):
    def convert(*_):
        calls.append(1)
        time.sleep(0.2)
        return IMDF

    return convert


async def while_converting(calls, first, then):
    """Starts ``first``, runs ``then`` while its conversion is in its thread."""
    task = asyncio.create_task(first)
    while not calls:
        await asyncio.sleep(0.01)
    await then
    await task


async def test_a_wake_during_the_conversion_does_not_convert_again(db, factory):
    await project(db)
    calls = []
    service = IfcModelService(factory, store=FakeStore(), converter=slow_converter(calls))

    await while_converting(calls, service.on_published(published()), service.retry_waiting())

    db.expire_all()
    assert len(calls) == 1
    assert (await db.get(IfcModel, "up-1")).status == READY


async def test_a_version_that_arrives_while_converting_is_converted_next(db, factory):
    await project(db)
    calls, store = [], FakeStore()
    service = IfcModelService(factory, store=store, converter=slow_converter(calls))

    newer = {**published(), "ObjectKey": "uc/B/up-1/v2.ifc"}
    await while_converting(calls, service.on_published(published()), service.on_published(newer))

    db.expire_all()
    model = await db.get(IfcModel, "up-1")
    assert [key for _bucket, key in store.reads] == ["uc/B/up-1/v1.ifc", "uc/B/up-1/v2.ifc"]
    assert (model.object_key, model.status) == ("uc/B/up-1/v2.ifc", READY)


async def test_failed_conversion_is_reported_on_the_building(db, factory):
    await project(db)

    def broken(*_):
        raise RuntimeError("not an IFC file")

    await IfcModelService(factory, store=FakeStore(), converter=broken).on_published(published())

    db.expire_all()
    building = (
        await db.execute(select(Building).where(Building.graph_node_id == "B"))
    ).scalar_one()
    assert building.geometry_status == FAILED
    assert "not an IFC file" in building.geometry_error
    assert building.imdf_data is None


class Gone(Exception):
    code = "NoSuchKey"


class FailingStore:
    def __init__(self, error):
        self.error = error

    def read(self, bucket, key):
        raise self.error


async def test_unreachable_store_keeps_the_model_waiting(db, factory):
    await project(db)
    service = IfcModelService(
        factory, store=FailingStore(ConnectionError("minio down")), converter=lambda *_: IMDF
    )

    await service.on_published(published())
    db.expire_all()
    assert (await db.get(IfcModel, "up-1")).status == WAITING
    building = (
        await db.execute(select(Building).where(Building.graph_node_id == "B"))
    ).scalar_one()
    assert building.geometry_status is None

    service._store = FakeStore()
    await service.retry_waiting()
    db.expire_all()
    assert (await db.get(IfcModel, "up-1")).status == READY


async def test_a_replayed_version_whose_object_is_gone_is_superseded(db, factory):
    await project(db)
    service = IfcModelService(factory, store=FakeStore(), converter=lambda *_: IMDF)
    await service.on_published(published())

    service._store = FailingStore(Gone("gone"))
    await service.on_published(published("up-0"))

    db.expire_all()
    assert (await db.get(IfcModel, "up-0")).status == SUPERSEDED
    building = (
        await db.execute(select(Building).where(Building.graph_node_id == "B"))
    ).scalar_one()
    assert (building.imdf_source_id, building.geometry_status) == ("up-1", READY)


async def test_a_new_address_converts_the_model_again(db, factory):
    events = graph()
    projector = await project(db, [e for e in events if not _is_address(e)])
    await IfcModelService(factory, store=FakeStore(), converter=lambda *_: IMDF).on_published(
        published()
    )

    for event in events:
        if _is_address(event):
            await projector.apply(db, event)

    db.expire_all()
    assert (await db.get(IfcModel, "up-1")).status == WAITING


def _is_address(event) -> bool:
    # The address node "A" and its edge to the building.
    return "A" in (getattr(event, "id", None), getattr(event, "subject", None))


async def test_model_without_spaces_keeps_the_previous_plan(db, factory):
    await project(db)
    service = IfcModelService(factory, store=FakeStore(), converter=lambda *_: IMDF)
    await service.on_published(published())

    service.converter = lambda *_: {"unit": {"features": []}}
    await service.on_published(published("up-2"))

    db.expire_all()
    building = (
        await db.execute(select(Building).where(Building.graph_node_id == "B"))
    ).scalar_one()
    assert building.imdf_source_id == "up-1"
    assert building.geometry_status == FAILED


async def test_withdrawn_model_takes_the_plan_away(db, factory):
    await project(db)
    service = IfcModelService(factory, store=FakeStore(), converter=lambda *_: IMDF)
    await service.on_published(published())

    await service.on_withdrawn("up-1")

    db.expire_all()
    building = (
        await db.execute(select(Building).where(Building.graph_node_id == "B"))
    ).scalar_one()
    assert building.imdf_data is None
    assert await db.get(IfcModel, "up-1") is None
