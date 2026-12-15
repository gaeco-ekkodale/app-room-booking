# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""The admin's view of a building: what is bookable, and why."""

import uuid
from typing import Literal

from pydantic import BaseModel, Field

#: "auto" follows the building default (rooms) or the name pattern (furniture).
Choice = Literal["auto", "yes", "no"]


def to_override(choice: Choice) -> bool | None:
    return None if choice == "auto" else choice == "yes"


def to_choice(override: bool | None) -> Choice:
    return "auto" if override is None else ("yes" if override else "no")


class FurnitureSetting(BaseModel):
    id: uuid.UUID
    name: str
    object_type: str | None
    matches_pattern: bool
    bookable: Choice
    is_bookable: bool


class RoomSetting(BaseModel):
    id: uuid.UUID
    name: str
    long_name: str | None
    area: float | None
    bookable: Choice
    is_bookable: bool
    open_plan: Choice
    is_open_plan: bool
    furniture: list[FurnitureSetting]


class LevelSetting(BaseModel):
    id: uuid.UUID
    name: str
    ordinal: int
    rooms: list[RoomSetting]
    # Furniture that hangs on the storey only.
    furniture: list[FurnitureSetting]


class BuildingSettings(BaseModel):
    id: uuid.UUID
    name: str
    rooms_bookable_default: bool
    desks_by_pattern: bool
    levels: list[LevelSetting]


class BuildingSettingsUpdate(BaseModel):
    rooms_bookable_default: bool | None = None
    desks_by_pattern: bool | None = None


class RoomSettingUpdate(BaseModel):
    bookable: Choice | None = None
    open_plan: Choice | None = None


class FurnitureSettingUpdate(BaseModel):
    bookable: Choice


class SelectionUpdate(BaseModel):
    """One change for several rooms and furniture of a building at once. `bookable` applies to
    both (room released / furniture is a desk), `open_plan` to the rooms only."""

    rooms: list[uuid.UUID] = Field(default_factory=list, max_length=1000)
    furniture: list[uuid.UUID] = Field(default_factory=list, max_length=1000)
    bookable: Choice | None = None
    open_plan: Choice | None = None
