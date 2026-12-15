# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""The database refuses overlapping confirmed bookings of one room or desk.

The row locks of app.services.booking serialise the requests of this service; the exclusion
constraints hold for every writer of the table. btree_gist lets the GiST index compare the uuid
ids with "=". A database that already holds overlapping confirmed bookings stops the upgrade:
they have to be resolved first (docs/developer/03-data-model.md, "Booking rules").

Revision ID: b9c0d1e2f3a4
Revises: a7b8c9d0e1f2
"""

from alembic import op

revision = "b9c0d1e2f3a4"
down_revision = "a7b8c9d0e1f2"
branch_labels = None
depends_on = None

OVERLAPS = {"ex_booking_room_overlap": "room_id", "ex_booking_desk_overlap": "desk_id"}


def upgrade() -> None:
    op.create_check_constraint("ck_booking_window", "bookings", "start_time < end_time")
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    # As SQL: op.create_exclude_constraint takes columns only, not the range expression.
    for name, column in OVERLAPS.items():
        op.execute(
            f"ALTER TABLE bookings ADD CONSTRAINT {name} EXCLUDE USING gist "
            f"({column} WITH =, tstzrange(start_time, end_time) WITH &&) "
            "WHERE (status = 'confirmed')"
        )


def downgrade() -> None:
    for name in OVERLAPS:
        op.drop_constraint(name, "bookings")
    op.drop_constraint("ck_booking_window", "bookings")
