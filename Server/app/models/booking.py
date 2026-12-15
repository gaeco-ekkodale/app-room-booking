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
from datetime import UTC, datetime
from enum import Enum as PyEnum

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, String, Text, text
from sqlalchemy.dialects.postgresql import UUID, ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base


class BookingStatus(str, PyEnum):
    confirmed = "confirmed"
    cancelled = "cancelled"


def _no_overlap(column: str) -> ExcludeConstraint:
    """No two confirmed bookings of one room (desk) overlap, whoever writes them: PostgreSQL
    refuses the second one, the row locks of app.services.booking only serialise this service.
    Half-open windows, as in the availability check: back-to-back bookings do not overlap.
    PostgreSQL only (btree_gist, migration b9c0d1e2f3a4); the SQLite of the tests has none."""
    return ExcludeConstraint(
        (column, "="),
        (text("tstzrange(start_time, end_time)"), "&&"),
        name=f"ex_booking_{column.removesuffix('_id')}_overlap",
        using="gist",
        where=text("status = 'confirmed'"),
    ).ddl_if(dialect="postgresql")


class Booking(Base):
    __tablename__ = "bookings"
    __table_args__ = (
        # Invariante: genau eines von room_id/desk_id muss gesetzt sein
        CheckConstraint(
            "(room_id IS NOT NULL AND desk_id IS NULL) OR "
            "(desk_id IS NOT NULL AND room_id IS NULL)",
            name="ck_booking_room_xor_desk",
        ),
        CheckConstraint("start_time < end_time", name="ck_booking_window"),
        _no_overlap("room_id"),
        _no_overlap("desk_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    room_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("rooms.id", ondelete="CASCADE"), nullable=True, index=True
    )
    desk_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("desks.id", ondelete="CASCADE"), nullable=True, index=True
    )
    start_time: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[BookingStatus] = mapped_column(
        Enum(BookingStatus, name="booking_status"),
        nullable=False,
        default=BookingStatus.confirmed,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )

    user: Mapped[User] = relationship("User", back_populates="bookings")
    room: Mapped[Room | None] = relationship(
        "Room", back_populates="bookings", foreign_keys=[room_id]
    )
    desk: Mapped[Desk | None] = relationship(
        "Desk", back_populates="bookings", foreign_keys=[desk_id]
    )
