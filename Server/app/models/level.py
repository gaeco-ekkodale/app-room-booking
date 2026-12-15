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
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base


class Level(Base):
    __tablename__ = "levels"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    building_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("buildings.id", ondelete="CASCADE"), nullable=False
    )
    imdf_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    short_name: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    elevation: Mapped[float | None] = mapped_column(Float, nullable=True)
    footprint: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # Set for rows projected from the gaeco graph (app.graph); empty for manual / IMDF imports.
    graph_node_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    global_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    # False once the node left the graph: kept so past bookings still resolve, but not bookable.
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    building: Mapped[Building] = relationship("Building", back_populates="levels")
    rooms: Mapped[list[Room]] = relationship(  # noqa: F821
        "Room", back_populates="level", cascade="all, delete-orphan"
    )
