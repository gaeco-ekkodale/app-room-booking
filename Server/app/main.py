# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

import asyncio
import contextlib
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import kafka
from .config import settings
from .database import AsyncSessionLocal
from .routers import (
    admin_router,
    auth_router,
    bookings_router,
    buildings_router,
    desks_router,
    occupancy_router,
    rooms_router,
    spaces_router,
    use_cases_router,
)
from .routers.progress import hub as progress_hub
from .routers.progress import router as progress_router

logging.basicConfig(level=settings.log_level.upper(), format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app_: FastAPI):
    """Runs the readers of the use cases, the state topics and the IFC files, the floor plan
    conversion, the event publisher and the progress hub next to the API."""
    if not settings.keycloak_client_id and not settings.is_development:
        raise RuntimeError("KEYCLOAK_CLIENT_ID not set: the service cannot check tokens.")
    tasks = [asyncio.create_task(progress_hub.broadcast())]
    if settings.graph_enabled:
        kafka.check()
        from .events.outbox import OutboxPublisher
        from .graph.ifc_models import IfcFileReader, IfcModelService
        from .graph.state import GraphStateReader
        from .graph.usecases import UseCaseReader, UseCases

        use_cases = UseCases()
        floor_plans = IfcModelService(AsyncSessionLocal)
        floor_plans.wake()  # files that waited when the service stopped
        state = GraphStateReader(AsyncSessionLocal, use_cases, on_saved=floor_plans.on_state_saved)
        app_.state.graph_state = state
        tasks += [
            asyncio.create_task(UseCaseReader(use_cases).consume()),
            asyncio.create_task(state.consume()),
            asyncio.create_task(IfcFileReader(floor_plans).consume()),
            asyncio.create_task(floor_plans.run()),
            asyncio.create_task(OutboxPublisher(AsyncSessionLocal).run()),
        ]
    else:
        logger.warning("KAFKA_ADDRESS is empty - buildings are not read from the graph")
    yield
    app_.state.graph_state = None
    for task in tasks:
        task.cancel()
    for task in tasks:
        with contextlib.suppress(asyncio.CancelledError):
            await task


app = FastAPI(
    lifespan=lifespan,
    title="RoomBooking API",
    description="Room and desk booking for the buildings in the gaeco graph, with indoor "
    "navigation where an IFC model provides the floor plans.",
    version="0.1.0",
    docs_url="/swagger",
    openapi_url="/openapi.json",
)

# Any origin, but without credentials: the API takes a bearer token, never a cookie. With
# credentials Starlette would echo every origin and allow it to send them.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(buildings_router)
app.include_router(rooms_router)
app.include_router(desks_router)
app.include_router(bookings_router)
app.include_router(occupancy_router)
app.include_router(admin_router)
app.include_router(spaces_router)
app.include_router(use_cases_router)
app.include_router(progress_router)


@app.get("/health", tags=["health"])
async def health() -> dict:
    return {"status": "ok"}
