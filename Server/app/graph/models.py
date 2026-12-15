# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""What the projection keeps of the graph.

Two layers:

* ``state_*``: what the state topic of each use case says, per use case, with the read position
  (app.graph.state). Only nodes of a kind a building is made of, and only relations under the
  predicates that build the tree, are kept.
* ``graph_*``: the graph across the use cases that are not hidden - a node exists while one of
  them shows it active, with the values of all of them; a relation while one of them has it.
  The booking tables (Building, Level, Room, Desk) are derived from these by
  app.graph.projector, always from the stored state, never by patching, so reading a topic
  again changes nothing.
"""

from datetime import UTC, datetime

from sqlalchemy import BigInteger, Boolean, DateTime, Index, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSON
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base


class GraphNode(Base):
    __tablename__ = "graph_nodes"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    # The first use case (by id) that shows the node.
    use_case_id: Mapped[str] = mapped_column(String(64), nullable=False)
    classification: Mapped[str] = mapped_column(String(512), nullable=False)
    # Property URI (lower case) -> value, from every use case that shows the node.
    properties: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)


class GraphRelation(Base):
    __tablename__ = "graph_relations"

    subject_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    predicate: Mapped[str] = mapped_column(String(512), primary_key=True)
    object_id: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)


class StateNode(Base):
    """An active node of one use case, as its state topic shows it."""

    __tablename__ = "state_nodes"

    use_case_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    node_id: Mapped[str] = mapped_column(String(64), primary_key=True, index=True)
    classification: Mapped[str] = mapped_column(String(512), nullable=False)
    #: The values the use case may read, keyed by property identifier.
    values: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    generation: Mapped[int] = mapped_column(Integer, nullable=False)


class StateRelation(Base):
    """A relation of one use case (predicate in lower case)."""

    __tablename__ = "state_relations"
    __table_args__ = (Index("ix_state_relations_key", "subject_id", "predicate", "object_id"),)

    use_case_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    subject_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    predicate: Mapped[str] = mapped_column(String(512), primary_key=True)
    object_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    generation: Mapped[int] = mapped_column(Integer, nullable=False)


class StateCheckpoint(Base):
    """How far the state topic of one use case has been read, saved with the data.

    ``topic_id`` tells a topic recreated under the same name; ``generation`` is what the rows of
    this read are written with; ``rebuilding`` marks a read from the first offset that has not
    reached the end yet; ``hidden`` marks a use case no longer assigned to the app: its rows stay,
    but the merged graph leaves them out.
    """

    __tablename__ = "state_checkpoints"

    topic: Mapped[str] = mapped_column(String(255), primary_key=True)
    use_case_id: Mapped[str] = mapped_column(String(64), nullable=False)
    next_offset: Mapped[int] = mapped_column(BigInteger, nullable=False)
    topic_id: Mapped[str] = mapped_column(String(64), nullable=False)
    generation: Mapped[int] = mapped_column(Integer, nullable=False)
    rebuilding: Mapped[bool] = mapped_column(Boolean, nullable=False)
    hidden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )


class IfcModel(Base):
    """The IFC file of one upload of the IFC Importer
    (``ekkodale.gaeco.app-ifc-importer.public.files``).

    Kept until the building it belongs to has been projected, and as the record of what the
    floor plan of a building was made from.
    """

    __tablename__ = "ifc_models"

    import_source_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    building_node_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    use_case_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    file_name: Mapped[str | None] = mapped_column(String(512), nullable=True)
    etag: Mapped[str | None] = mapped_column(String(255), nullable=True)
    bucket: Mapped[str] = mapped_column(String(255), nullable=False)
    object_key: Mapped[str] = mapped_column(String(1024), nullable=False)
    # waiting (for its building) / ready / failed / superseded
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="waiting")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )
