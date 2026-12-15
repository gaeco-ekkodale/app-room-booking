# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Buildings, storeys, spaces and desks from the gaeco graph.

Graph columns on the booking tables, the projection tables (graph_nodes, graph_relations) and
the consumer's read positions. Desks may now hang on a storey without a room.

Revision ID: c8d9e0f1a2b3
Revises: b7c1d2e3f4a5
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "c8d9e0f1a2b3"
down_revision = "b7c1d2e3f4a5"
branch_labels = None
depends_on = None

GRAPH_TABLES = ("buildings", "levels", "rooms", "desks")


def upgrade() -> None:
    for table in GRAPH_TABLES:
        op.add_column(table, sa.Column("graph_node_id", sa.String(length=64), nullable=True))
        op.create_unique_constraint(f"uq_{table}_graph_node_id", table, ["graph_node_id"])
        op.add_column(
            table,
            sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        )
    for table in ("levels", "rooms", "desks"):
        op.add_column(table, sa.Column("global_id", sa.String(length=64), nullable=True))
        op.create_index(f"ix_{table}_global_id", table, ["global_id"])

    op.add_column("buildings", sa.Column("use_case_id", sa.String(length=64), nullable=True))
    op.create_index("ix_buildings_use_case_id", "buildings", ["use_case_id"])

    op.add_column("rooms", sa.Column("open_plan_override", sa.Boolean(), nullable=True))
    op.add_column("rooms", sa.Column("long_name", sa.String(length=255), nullable=True))
    op.add_column("rooms", sa.Column("area", sa.Float(), nullable=True))

    op.alter_column("desks", "room_id", existing_type=postgresql.UUID(), nullable=True)
    op.add_column("desks", sa.Column("level_id", postgresql.UUID(as_uuid=True), nullable=True))
    op.create_foreign_key(
        "fk_desks_level_id", "desks", "levels", ["level_id"], ["id"], ondelete="CASCADE"
    )
    op.create_index("ix_desks_level_id", "desks", ["level_id"])
    op.add_column("desks", sa.Column("object_type", sa.String(length=255), nullable=True))
    op.execute(
        "UPDATE desks SET level_id = rooms.level_id FROM rooms WHERE desks.room_id = rooms.id"
    )

    op.create_table(
        "graph_nodes",
        sa.Column("id", sa.String(length=64), primary_key=True),
        sa.Column("use_case_id", sa.String(length=64), nullable=False),
        sa.Column("classification", sa.String(length=512), nullable=False),
        sa.Column("properties", sa.JSON(), nullable=False),
    )
    op.create_table(
        "graph_relations",
        sa.Column("subject_id", sa.String(length=64), primary_key=True),
        sa.Column("predicate", sa.String(length=512), primary_key=True),
        sa.Column("object_id", sa.String(length=64), primary_key=True),
    )
    op.create_index("ix_graph_relations_object_id", "graph_relations", ["object_id"])
    op.create_table(
        "consumer_checkpoints",
        sa.Column("consumer_group", sa.String(length=255), primary_key=True),
        sa.Column("topic", sa.String(length=255), primary_key=True),
        sa.Column("partition", sa.Integer(), primary_key=True),
        sa.Column("next_offset", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("consumer_checkpoints")
    op.drop_index("ix_graph_relations_object_id", table_name="graph_relations")
    op.drop_table("graph_relations")
    op.drop_table("graph_nodes")

    op.drop_column("desks", "object_type")
    op.drop_index("ix_desks_level_id", table_name="desks")
    op.drop_constraint("fk_desks_level_id", "desks", type_="foreignkey")
    op.drop_column("desks", "level_id")
    # Desks hanging on a storey cannot exist before this revision. Deleting them also deletes
    # their bookings (bookings.desk_id ON DELETE CASCADE) - the downgrade loses those bookings.
    op.execute("DELETE FROM desks WHERE room_id IS NULL")
    op.alter_column("desks", "room_id", existing_type=postgresql.UUID(), nullable=False)

    op.drop_column("rooms", "area")
    op.drop_column("rooms", "long_name")
    op.drop_column("rooms", "open_plan_override")
    op.drop_index("ix_buildings_use_case_id", table_name="buildings")
    op.drop_column("buildings", "use_case_id")
    for table in ("levels", "rooms", "desks"):
        op.drop_index(f"ix_{table}_global_id", table_name=table)
        op.drop_column(table, "global_id")
    for table in GRAPH_TABLES:
        op.drop_column(table, "is_active")
        op.drop_constraint(f"uq_{table}_graph_node_id", table, type_="unique")
        op.drop_column(table, "graph_node_id")
