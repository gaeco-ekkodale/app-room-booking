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
from datetime import datetime
from typing import Any

from pydantic import BaseModel, computed_field


class BuildingCreate(BaseModel):
    name: str
    address: str | None = None
    lat: float | None = None
    lon: float | None = None


class BuildingUpdate(BaseModel):
    name: str | None = None
    address: str | None = None
    lat: float | None = None
    lon: float | None = None


class BuildingRead(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    name: str
    address: str | None
    lat: float | None
    lon: float | None
    imdf_data: dict[str, Any] | None
    created_at: datetime
    graph_node_id: str | None = None
    use_case_id: str | None = None
    # none / waiting / converting / ready / failed - see app.graph.ifc_models
    geometry_status: str | None = None
    geometry_error: str | None = None

    @computed_field
    @property
    def has_geometry(self) -> bool:
        """Whether the navigation can show this building (it has an IMDF floor plan)."""
        return self.imdf_data is not None
