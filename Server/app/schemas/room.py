# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

import uuid
from typing import Any

from pydantic import BaseModel


class RoomCreate(BaseModel):
    level_id: uuid.UUID
    name: str
    category: str = "room"
    capacity: int | None = None
    features: list[str] | None = None
    is_open_plan: bool = False
    geometry: dict[str, Any] | None = None


class RoomUpdate(BaseModel):
    name: str | None = None
    category: str | None = None
    capacity: int | None = None
    features: list[str] | None = None
    # For rooms from the graph this pins the open-plan flag (open_plan_override); otherwise it is
    # derived from whether desks are assigned. reset_open_plan returns to the derived value.
    is_open_plan: bool | None = None
    reset_open_plan: bool = False


class RoomRead(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    level_id: uuid.UUID
    imdf_id: str | None
    name: str
    category: str
    capacity: int | None
    features: list[str] | None
    is_open_plan: bool
    open_plan_override: bool | None = None
    # Released by an admin (app.services.space_rules) - the map offers booking only then.
    is_bookable: bool = False
    geometry: dict[str, Any] | None
    long_name: str | None = None
    area: float | None = None
    graph_node_id: str | None = None
    global_id: str | None = None
