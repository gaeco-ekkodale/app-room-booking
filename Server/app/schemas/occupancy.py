# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""What is free in a building for a time window - the table view of the booking app."""
import uuid
from datetime import datetime

from pydantic import BaseModel


class DeskOccupancy(BaseModel):
    id: uuid.UUID
    name: str
    free: bool
    # The caller's own confirmed booking in the window, if any (to offer "cancel").
    my_booking_id: uuid.UUID | None = None


class RoomOccupancy(BaseModel):
    id: uuid.UUID
    name: str
    long_name: str | None
    area: float | None
    capacity: int | None
    is_open_plan: bool
    has_geometry: bool
    # Free when nobody booked the room. An open-plan room is never booked as a whole; its desks
    # say how much space is left.
    free: bool
    my_booking_id: uuid.UUID | None = None
    desks: list[DeskOccupancy]


class LevelOccupancy(BaseModel):
    id: uuid.UUID
    name: str
    ordinal: int
    rooms: list[RoomOccupancy]
    # Desks that hang on the storey only (no room known).
    desks: list[DeskOccupancy]


class BuildingOccupancy(BaseModel):
    building_id: uuid.UUID
    building_name: str
    has_geometry: bool
    start_time: datetime
    end_time: datetime
    levels: list[LevelOccupancy]
