#!/bin/sh
# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

set -e

echo "Running database migrations..."
alembic upgrade head
echo "Migrations done."

exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-80}" --log-level "${LOG_LEVEL:-info}"
