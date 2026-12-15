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
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, model_validator

from ..events.payloads import as_utc
from ..models.booking import BookingStatus

#: A moment of a booking window, in UTC. One without a zone counts as UTC, as everywhere in the
#: service; so a window mixing both compares instead of failing.
UtcDateTime = Annotated[datetime, AfterValidator(as_utc)]
#: The length of the title column; the notes are free text, but not unlimited.
TITLE_MAX = 255
NOTES_MAX = 2000


class BookingCreate(BaseModel):
    room_id: uuid.UUID | None = None
    desk_id: uuid.UUID | None = None
    start_time: UtcDateTime
    end_time: UtcDateTime
    title: str | None = Field(None, max_length=TITLE_MAX)
    notes: str | None = Field(None, max_length=NOTES_MAX)

    @model_validator(mode="after")
    def check_room_xor_desk(self) -> BookingCreate:
        if (self.room_id is None) == (self.desk_id is None):
            raise ValueError("Exactly one of room_id or desk_id must be set.")
        if self.start_time >= self.end_time:
            raise ValueError("start_time must be before end_time.")
        return self


class BookingUpdate(BaseModel):
    start_time: UtcDateTime | None = None
    end_time: UtcDateTime | None = None
    title: str | None = Field(None, max_length=TITLE_MAX)
    notes: str | None = Field(None, max_length=NOTES_MAX)
    status: BookingStatus | None = None

    @model_validator(mode="after")
    def check_times(self) -> BookingUpdate:
        if self.start_time and self.end_time and self.start_time >= self.end_time:
            raise ValueError("start_time must be before end_time.")
        return self


class BookingTarget(BaseModel):
    room_id: uuid.UUID | None = None
    desk_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def check_room_xor_desk(self) -> BookingTarget:
        if (self.room_id is None) == (self.desk_id is None):
            raise ValueError("Exactly one of room_id or desk_id must be set.")
        return self


class BookingBatchCreate(BaseModel):
    """Several rooms/desks for the same window, booked together or not at all."""

    items: list[BookingTarget]
    start_time: UtcDateTime
    end_time: UtcDateTime
    title: str | None = Field(None, max_length=TITLE_MAX)
    notes: str | None = Field(None, max_length=NOTES_MAX)

    @model_validator(mode="after")
    def check(self) -> BookingBatchCreate:
        if not self.items:
            raise ValueError("Select at least one room or desk.")
        if len(self.items) > 100:
            raise ValueError("At most 100 places per booking.")
        if self.start_time >= self.end_time:
            raise ValueError("start_time must be before end_time.")
        return self


class BookingRead(BaseModel):
    model_config = {"from_attributes": True}

    id: uuid.UUID
    user_id: uuid.UUID
    room_id: uuid.UUID | None
    desk_id: uuid.UUID | None
    start_time: datetime
    end_time: datetime
    title: str | None
    notes: str | None
    status: BookingStatus
    created_at: datetime


class BookingReadDetailed(BookingRead):
    room_name: str | None = None
    room_long_name: str | None = None
    desk_name: str | None = None
    level_name: str | None = None
    building_name: str | None = None
    building_id: uuid.UUID | None = None
    level_id: uuid.UUID | None = None
    room_imdf_id: str | None = None
    # "ok", "locked" (an admin took it out of booking) or "removed" (gone from the building
    # model) - a booking is never cancelled for that, but its owner should know.
    space_state: Literal["ok", "locked", "removed"] = "ok"


class AvailabilitySlot(BaseModel):
    start_time: datetime
    end_time: datetime
    is_available: bool
