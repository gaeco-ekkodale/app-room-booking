# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""A room or desk found by its graph node - what the node viewer in other apps shows."""

import uuid
from typing import Literal

from pydantic import BaseModel

# Why a place cannot be booked:
# not_released - not released by an admin (or its room is not)
# not_desk     - furniture that is not a desk
# open_plan    - an open-plan room: its desks are booked, not the room
# whole_room   - a desk in a room that is booked as a whole
# removed      - gone from the building model
Refusal = Literal["not_released", "not_desk", "open_plan", "whole_room", "removed"]


class SpaceAtNode(BaseModel):
    kind: Literal["room", "desk"]
    id: uuid.UUID
    name: str
    # The room: the room itself, or the room the desk stands in (a desk may hang on its storey).
    room_id: uuid.UUID | None = None
    room_name: str | None = None
    room_long_name: str | None = None
    level_id: uuid.UUID | None = None
    level_name: str | None = None
    building_id: uuid.UUID | None = None
    building_name: str | None = None
    bookable: bool
    reason: Refusal | None = None
    # Only with a window: whether someone has it then, and the caller's own booking.
    free: bool | None = None
    my_booking_id: uuid.UUID | None = None
