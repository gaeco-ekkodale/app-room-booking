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


class DeskCreate(BaseModel):
    room_id: uuid.UUID
    name: str
    features: list[str] | None = None
    geometry: dict[str, Any] | None = None


class DeskUpdate(BaseModel):
    name: str | None = None
    features: list[str] | None = None
    geometry: dict[str, Any] | None = None


class DeskRead(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    # Desks from the graph may hang on their storey only (no room known).
    room_id: uuid.UUID | None
    level_id: uuid.UUID | None = None
    name: str
    object_type: str | None = None
    graph_node_id: str | None = None
    global_id: str | None = None
    is_bookable: bool = False
    features: list[str] | None
    geometry: dict[str, Any] | None
