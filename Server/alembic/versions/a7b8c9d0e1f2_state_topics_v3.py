# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""The state topics of the v3 contract: per use case state with its read position.

The graph projection is read again from the state topics, so the merged graph starts empty;
bookings, rooms and desks keep their rows and are matched again by their graph node ids.

Revision ID: a7b8c9d0e1f2
Revises: f6a7b8c9d0e1
"""

import sqlalchemy as sa

from alembic import op

revision = "a7b8c9d0e1f2"
down_revision = "f6a7b8c9d0e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_table("consumer_checkpoints")
    op.execute("DELETE FROM graph_relations")
    op.execute("DELETE FROM graph_nodes")
    op.add_column("ifc_models", sa.Column("etag", sa.String(length=255), nullable=True))

    op.create_table(
        "state_nodes",
        sa.Column("use_case_id", sa.String(length=64), primary_key=True),
        sa.Column("node_id", sa.String(length=64), primary_key=True),
        sa.Column("classification", sa.String(length=512), nullable=False),
        sa.Column("values", sa.JSON(), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
    )
    op.create_index("ix_state_nodes_node_id", "state_nodes", ["node_id"])
    op.create_table(
        "state_relations",
        sa.Column("use_case_id", sa.String(length=64), primary_key=True),
        sa.Column("subject_id", sa.String(length=64), primary_key=True),
        sa.Column("predicate", sa.String(length=512), primary_key=True),
        sa.Column("object_id", sa.String(length=64), primary_key=True),
        sa.Column("generation", sa.Integer(), nullable=False),
    )
    op.create_index(
        "ix_state_relations_key", "state_relations", ["subject_id", "predicate", "object_id"]
    )
    op.create_table(
        "state_checkpoints",
        sa.Column("topic", sa.String(length=255), primary_key=True),
        sa.Column("use_case_id", sa.String(length=64), nullable=False),
        sa.Column("next_offset", sa.BigInteger(), nullable=False),
        sa.Column("topic_id", sa.String(length=64), nullable=False),
        sa.Column("generation", sa.Integer(), nullable=False),
        sa.Column("rebuilding", sa.Boolean(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("state_checkpoints")
    op.drop_index("ix_state_relations_key", table_name="state_relations")
    op.drop_table("state_relations")
    op.drop_index("ix_state_nodes_node_id", table_name="state_nodes")
    op.drop_table("state_nodes")
    op.drop_column("ifc_models", "etag")
    op.create_table(
        "consumer_checkpoints",
        sa.Column("consumer_group", sa.String(length=255), primary_key=True),
        sa.Column("topic", sa.String(length=255), primary_key=True),
        sa.Column("partition", sa.Integer(), primary_key=True),
        sa.Column("next_offset", sa.BigInteger(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
