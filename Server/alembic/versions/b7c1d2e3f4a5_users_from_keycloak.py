# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Users come from Keycloak: keycloak_subject replaces the local password.

Existing rows (local logins) keep their bookings; their subject becomes "legacy:<email>", so
they no longer match any token and the person gets a fresh user on the next sign-in.

Revision ID: b7c1d2e3f4a5
Revises: a1b2c3d4e5f6
"""

import sqlalchemy as sa

from alembic import op

revision = "b7c1d2e3f4a5"
down_revision = "a1b2c3d4e5f6"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("keycloak_subject", sa.String(length=255), nullable=True))
    op.execute("UPDATE users SET keycloak_subject = 'legacy:' || email")
    op.alter_column("users", "keycloak_subject", nullable=False)
    op.create_index("ix_users_keycloak_subject", "users", ["keycloak_subject"], unique=True)
    # Keycloak owns the e-mail address; it is no longer this table's identity.
    op.drop_index("ix_users_email", table_name="users")
    op.create_index("ix_users_email", "users", ["email"], unique=False)
    op.drop_column("users", "hashed_password")


def downgrade() -> None:
    op.add_column(
        "users",
        sa.Column("hashed_password", sa.String(length=255), nullable=False, server_default=""),
    )
    # Not unique again: a legacy row and a Keycloak row of the same person share the email.
    op.drop_index("ix_users_keycloak_subject", table_name="users")
    op.drop_column("users", "keycloak_subject")
