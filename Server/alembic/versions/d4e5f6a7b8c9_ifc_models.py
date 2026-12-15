# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Floor plans from the IFC models the IFC Importer archives.

Revision ID: d4e5f6a7b8c9
Revises: c8d9e0f1a2b3
"""

import sqlalchemy as sa

from alembic import op

revision = "d4e5f6a7b8c9"
down_revision = "c8d9e0f1a2b3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("buildings", sa.Column("imdf_source_id", sa.String(length=64), nullable=True))
    op.add_column("buildings", sa.Column("geometry_status", sa.String(length=32), nullable=True))
    op.add_column("buildings", sa.Column("geometry_error", sa.Text(), nullable=True))
    op.create_table(
        "ifc_models",
        sa.Column("import_source_id", sa.String(length=64), primary_key=True),
        sa.Column("building_node_id", sa.String(length=64), nullable=False),
        sa.Column("use_case_id", sa.String(length=64), nullable=True),
        sa.Column("file_name", sa.String(length=512), nullable=True),
        sa.Column("bucket", sa.String(length=255), nullable=False),
        sa.Column("object_key", sa.String(length=1024), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ifc_models_building_node_id", "ifc_models", ["building_node_id"])


def downgrade() -> None:
    op.drop_index("ix_ifc_models_building_node_id", table_name="ifc_models")
    op.drop_table("ifc_models")
    op.drop_column("buildings", "geometry_error")
    op.drop_column("buildings", "geometry_status")
    op.drop_column("buildings", "imdf_source_id")
