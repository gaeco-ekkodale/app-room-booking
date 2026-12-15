# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

from .admin import router as admin_router
from .auth import router as auth_router
from .bookings import router as bookings_router
from .buildings import router as buildings_router
from .desks import router as desks_router
from .occupancy import router as occupancy_router
from .rooms import router as rooms_router
from .spaces import router as spaces_router
from .use_cases import router as use_cases_router

__all__ = [
    "admin_router",
    "auth_router",
    "buildings_router",
    "rooms_router",
    "desks_router",
    "bookings_router",
    "occupancy_router",
    "spaces_router",
    "use_cases_router",
]
