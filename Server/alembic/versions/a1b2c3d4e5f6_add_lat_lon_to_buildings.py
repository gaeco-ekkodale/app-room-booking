# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""add lat lon to buildings

Revision ID: a1b2c3d4e5f6
Revises: 0f22c5a03cbe
Create Date: 2026-05-27 00:00:00.000000

"""
from alembic import op
import sqlalchemy as sa

revision = 'a1b2c3d4e5f6'
down_revision = '0f22c5a03cbe'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE buildings ADD COLUMN IF NOT EXISTS lat DOUBLE PRECISION"
    )
    op.execute(
        "ALTER TABLE buildings ADD COLUMN IF NOT EXISTS lon DOUBLE PRECISION"
    )


def downgrade() -> None:
    op.drop_column('buildings', 'lon')
    op.drop_column('buildings', 'lat')
