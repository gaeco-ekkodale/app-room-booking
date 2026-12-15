# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""The use cases assigned to this app in PlatformConfig, the ones whose buildings it reads."""

import logging

from fastapi import APIRouter, HTTPException, Request, status

from ..schemas.use_case import AssignedUseCases, UseCaseRead
from .deps import CurrentUser

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/use-cases", tags=["use cases"])


@router.get("/assigned", response_model=AssignedUseCases)
async def assigned_use_cases(request: Request, _: CurrentUser):
    """The assigned use cases. Asking starts the readers of use cases assigned since the last
    time."""
    state = getattr(request.app.state, "graph_state", None)
    if state is None:
        return AssignedUseCases(graph=False, use_cases=[])
    try:
        ids = await state.sync()
    except Exception as error:  # noqa: BLE001 - the broker is away or refuses the login
        logger.warning("Could not ask Kafka for the assigned use cases: %s", error)
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "The assigned use cases cannot be read right now"
        ) from error
    names = state.use_cases.names
    use_cases = [UseCaseRead(id=i, name=names.get(i, i)) for i in ids]
    return AssignedUseCases(graph=True, use_cases=sorted(use_cases, key=lambda u: u.name.lower()))
