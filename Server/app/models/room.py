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

from sqlalchemy import Boolean, Float, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import ARRAY, JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base


class Room(Base):
    __tablename__ = "rooms"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    level_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("levels.id", ondelete="CASCADE"), nullable=False
    )
    imdf_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="room")
    capacity: Mapped[int | None] = mapped_column(Integer, nullable=True)
    features: Mapped[list[str] | None] = mapped_column(ARRAY(String), nullable=True)
    # Open plan = booked per desk only. For graph rooms it follows from whether desks are assigned
    # to the room, unless an admin pinned it with open_plan_override.
    is_open_plan: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    open_plan_override: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    # Bookable as a whole: the admin's choice, else the building default (space_rules);
    # is_bookable holds the effective value.
    bookable_override: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    is_bookable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    geometry: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    long_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    area: Mapped[float | None] = mapped_column(Float, nullable=True)
    # Set for rows projected from the gaeco graph (app.graph); empty for manual / IMDF imports.
    graph_node_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    global_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    # False once the node left the graph: kept so past bookings still resolve, but not bookable.
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    level: Mapped[Level] = relationship("Level", back_populates="rooms")
    desks: Mapped[list[Desk]] = relationship(  # noqa: F821
        "Desk", back_populates="room", cascade="all, delete-orphan"
    )
    # Deleted with the room, as the foreign key does (ON DELETE CASCADE). Without it the ORM
    # would set room_id to NULL first, which ck_booking_room_xor_desk refuses.
    bookings: Mapped[list[Booking]] = relationship(  # noqa: F821
        "Booking",
        back_populates="room",
        foreign_keys="Booking.room_id",
        cascade="all, delete-orphan",
    )
