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

from sqlalchemy import Boolean, ForeignKey, String
from sqlalchemy.dialects.postgresql import ARRAY, JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base


class Desk(Base):
    __tablename__ = "desks"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # A desk from the graph hangs at least on its storey; the room is known when the graph says
    # so (space containsElement furniture) or the floor plan places it inside one.
    room_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rooms.id", ondelete="CASCADE"), nullable=True
    )
    level_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("levels.id", ondelete="CASCADE"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    features: Mapped[list[str] | None] = mapped_column(ARRAY(String), nullable=True)
    geometry: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    object_type: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # Every piece of furniture from the graph is a row here; whether it is a bookable desk is
    # the admin's choice, else the name pattern (space_rules). is_bookable holds the result.
    matches_pattern: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    bookable_override: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    is_bookable: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Set for rows projected from the gaeco graph (app.graph); empty for manual / IMDF imports.
    graph_node_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    global_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    # False once the node left the graph: kept so past bookings still resolve, but not bookable.
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    room: Mapped[Room | None] = relationship("Room", back_populates="desks")
    level: Mapped[Level | None] = relationship("Level")
    # Deleted with the desk, as the foreign key does (ON DELETE CASCADE). Without it the ORM
    # would set desk_id to NULL first, which ck_booking_room_xor_desk refuses.
    bookings: Mapped[list[Booking]] = relationship(  # noqa: F821
        "Booking",
        back_populates="desk",
        foreign_keys="Booking.desk_id",
        cascade="all, delete-orphan",
    )
