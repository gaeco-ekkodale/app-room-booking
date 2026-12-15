# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Admin settings: what is bookable per building, room and piece of furniture.

Nothing is bookable until an admin releases it: buildings start with automatic release off,
existing ones included. Existing desks matched the name pattern (only those were projected).

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
"""

import sqlalchemy as sa

from alembic import op

revision = "e5f6a7b8c9d0"
down_revision = "d4e5f6a7b8c9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "buildings",
        sa.Column("rooms_bookable_default", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "buildings",
        sa.Column("desks_by_pattern", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column("rooms", sa.Column("bookable_override", sa.Boolean(), nullable=True))
    op.add_column(
        "rooms", sa.Column("is_bookable", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.add_column(
        "desks",
        sa.Column("matches_pattern", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.add_column("desks", sa.Column("bookable_override", sa.Boolean(), nullable=True))
    op.add_column(
        "desks", sa.Column("is_bookable", sa.Boolean(), nullable=False, server_default=sa.false())
    )


def downgrade() -> None:
    for table, column in (
        ("desks", "is_bookable"),
        ("desks", "bookable_override"),
        ("desks", "matches_pattern"),
        ("rooms", "is_bookable"),
        ("rooms", "bookable_override"),
        ("buildings", "desks_by_pattern"),
        ("buildings", "rooms_bookable_default"),
    ):
        op.drop_column(table, column)
