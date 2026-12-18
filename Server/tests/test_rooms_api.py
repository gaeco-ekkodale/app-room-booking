# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Room API: inactive graph rows are hidden, the open-plan flag of graph rooms can be pinned."""

from app.models.building import Building
from app.models.desk import Desk
from app.models.level import Level
from app.models.room import Room


async def _graph_room(db):
    building = Building(name="Musterhaus", graph_node_id="B")
    level = Level(building=building, name="EG", graph_node_id="S0")
    room = Room(level=level, name="1", graph_node_id="R1")
    gone = Room(level=level, name="old", graph_node_id="R9", is_active=False)
    db.add_all([building, level, room, gone])
    await db.commit()
    return level, room


async def test_inactive_rooms_are_not_listed(client, db):
    level, _room = await _graph_room(db)

    response = await client.get("/rooms/", params={"level_id": str(level.id)})

    assert [r["name"] for r in response.json()] == ["1"]


async def test_admin_pins_and_resets_the_open_plan_flag(client, db):
    _level, room = await _graph_room(db)

    pinned = await client.patch(f"/rooms/{room.id}", json={"is_open_plan": True})
    assert pinned.json()["is_open_plan"] is True
    assert pinned.json()["open_plan_override"] is True

    db.add(
        Desk(room=room, level=room.level, name="Tisch", graph_node_id="D1", bookable_override=True)
    )
    await db.commit()
    reset = await client.patch(f"/rooms/{room.id}", json={"reset_open_plan": True})
    assert reset.json()["open_plan_override"] is None
    assert reset.json()["is_open_plan"] is True  # derived: it has a desk


async def test_buildings_report_whether_they_have_geometry(client, db):
    db.add_all([Building(name="A", imdf_data={"unit": {}}), Building(name="B")])
    await db.commit()

    response = await client.get("/buildings/")

    assert {b["name"]: b["has_geometry"] for b in response.json()} == {"A": True, "B": False}
