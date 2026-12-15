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

from sqlalchemy import Boolean, DateTime, Double, String, Text
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base


class Building(Base):
    __tablename__ = "buildings"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    address: Mapped[str | None] = mapped_column(Text, nullable=True)
    lat: Mapped[float | None] = mapped_column(Double, nullable=True)
    lon: Mapped[float | None] = mapped_column(Double, nullable=True)
    imdf_data: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # The building's root node: an IBPDI building, or an IfcBuilding no IBPDI building links to.
    graph_node_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    use_case_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Geometry from the IFC model the IFC Importer archived (app.graph.ifc_models):
    # which upload it came from, and how converting it went.
    imdf_source_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    geometry_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    geometry_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Admin settings (app.services.space_rules). Rooms are not bookable until released, unless
    # the admin lets this building release them automatically.
    rooms_bookable_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    desks_by_pattern: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )

    levels: Mapped[list[Level]] = relationship(  # noqa: F821
        "Level", back_populates="building", cascade="all, delete-orphan"
    )
