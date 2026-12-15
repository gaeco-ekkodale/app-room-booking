# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

from fastapi import APIRouter

from ..schemas.user import UserRead
from .deps import CurrentUser

router = APIRouter(tags=["auth"])


@router.get("/me", response_model=UserRead)
async def me(current_user: CurrentUser):
    """The signed-in user as this app knows it (role derived from the Keycloak token)."""
    return current_user
