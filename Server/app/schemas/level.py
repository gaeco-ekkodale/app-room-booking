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


class LevelRead(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    building_id: uuid.UUID
    imdf_id: str | None
    name: str
    short_name: str | None
    ordinal: int
    elevation: float | None
    footprint: dict[str, Any] | None
    graph_node_id: str | None = None
    global_id: str | None = None
