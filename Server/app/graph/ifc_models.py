# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Floor plans from the IFC files the IFC Importer publishes.

The IFC Importer announces the file of every upload on
``ekkodale.gaeco.app-ifc-importer.public.files`` (compacted, key = upload id, ``IfcFileUpserted``;
a tombstone removes the upload). This downloads the file from the object store, converts it with
ifc2imdf and stores the IMDF on the building the upload belongs to - the IBPDI building, which is
the root of the bookable building here.
app.graph.geometry then puts the shapes on storeys, rooms and desks.

A file can arrive before its building has been projected (two topics, no order between them);
it then waits and is converted once the state reader has saved a chunk (``wake``). A download
that fails for an outage is tried again after a growing pause; nothing runs while all is done.

Coordinates: the building's IBPDI address wins over the model's own site, because unlocated
Revit models carry Revit's default site (Munich). Only without an address does the model's
IfcMapConversion / IfcSite place it.
"""

from __future__ import annotations

import asyncio
import json
import logging
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

from sqlalchemy import func, select

from ..config import Settings, settings
from ..models.building import Building
from ..progress import ProgressBoard, board
from ..services.imdf_import import _parse_imdf_zip
from .geometry import link_geometry
from .models import IfcModel
from .replay import ReplayReader

logger = logging.getLogger(__name__)

TOPIC = "ekkodale.gaeco.app-ifc-importer.public.files"
UPSERTED = "IfcFileUpserted"
STREAM = "floorPlans"

WAITING, READY, FAILED, SUPERSEDED = "waiting", "ready", "failed", "superseded"


def _is_gone(error: Exception) -> bool:
    """The object or its bucket does not exist (any more) - as opposed to an outage."""
    return getattr(error, "code", None) in ("NoSuchKey", "NoSuchBucket")


class ObjectStore:
    """Reads the IFC files from the platform's object store (S3, SeaweedFS)."""

    def __init__(self, config: Settings = settings):
        from minio import Minio

        address = urlparse(
            config.s3_address if "://" in config.s3_address else f"http://{config.s3_address}"
        )
        self.client = Minio(
            address.netloc,
            access_key=config.s3_access_key,
            secret_key=config.s3_secret_key,
            secure=address.scheme == "https",
        )

    def read(self, bucket: str, key: str) -> bytes:
        response = self.client.get_object(bucket, key)
        try:
            return response.read()
        finally:
            response.close()
            response.release_conn()


def convert_model(content: bytes, lat: float | None, lon: float | None) -> dict:
    """IFC bytes -> parsed IMDF (the shape Building.imdf_data holds)."""
    from ifc2imdf.builder import convert

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "model.ifc"
        path.write_bytes(content)
        zip_bytes, _name = convert(path, override_lat=lat, override_lon=lon)
    return _parse_imdf_zip(zip_bytes)


class IfcModelService:
    #: Pauses before a failed download is tried again, growing up to the last.
    RETRY_DELAYS_S = (5.0, 15.0, 60.0, 300.0)

    def __init__(
        self, session_factory, store=None, converter=convert_model, progress: ProgressBoard = board
    ):
        self.session_factory = session_factory
        self._store = store
        self.converter = converter
        self.progress = progress
        self._wake: asyncio.Event | None = None
        self._failures = 0
        self._retry: asyncio.TimerHandle | None = None
        # Uploads being converted, and those asked for again meanwhile.
        self._converting: set[str] = set()
        self._again: set[str] = set()

    @property
    def store(self):
        if self._store is None:
            self._store = ObjectStore()
        return self._store

    async def on_published(self, event: dict) -> None:
        """An ``IfcFileUpserted``: a new upload, or a new version of one. The same file again
        (a read from the start of the topic) changes nothing."""
        source_id = event["ImportSourceId"]
        async with self.session_factory() as session:
            model = await session.get(IfcModel, source_id)
            if model is not None and (model.bucket, model.object_key) == (
                event["Bucket"],
                event["ObjectKey"],
            ):
                return
            if model is None:
                model = IfcModel(import_source_id=source_id)
                session.add(model)
            model.building_node_id = event["BuildingNodeId"]
            model.use_case_id = event.get("UseCaseId")
            model.file_name = event.get("Name")
            model.etag = event.get("Etag")
            model.bucket = event["Bucket"]
            model.object_key = event["ObjectKey"]
            model.status, model.error = WAITING, None
            await session.commit()
        await self.process(source_id)
        await self.report()

    async def on_withdrawn(self, source_id: str) -> None:
        """The upload is gone: its floor plan goes with it."""
        async with self.session_factory() as session:
            buildings = (
                await session.execute(select(Building).where(Building.imdf_source_id == source_id))
            ).scalars()
            for building in buildings:
                building.imdf_data = None
                building.imdf_source_id = None
                building.geometry_status, building.geometry_error = None, None
                logger.info("Floor plan of %s withdrawn with its IFC model", building.name)
            model = await session.get(IfcModel, source_id)
            if model is not None:
                await session.delete(model)
            await session.commit()
        await self.report()

    async def known(self) -> set[str]:
        async with self.session_factory() as session:
            return set((await session.execute(select(IfcModel.import_source_id))).scalars())

    async def process(self, source_id: str, retry: bool = False) -> None:
        """Converts a waiting model once its building exists. A model whose download fails
        for an outage stays waiting and is tried again after a pause.

        One conversion per upload at a time: the file's message and a wake of the state reader
        often come together. A call during a conversion only asks for another look once it is
        done, which converts a version that arrived meanwhile."""
        if source_id in self._converting:
            self._again.add(source_id)
            return
        self._converting.add(source_id)
        try:
            await self._process(source_id, retry)
        finally:
            self._converting.discard(source_id)
        if source_id in self._again:
            self._again.discard(source_id)
            await self.process(source_id, retry=True)

    async def _process(self, source_id: str, retry: bool) -> None:
        async with self.session_factory() as session:
            model = await session.get(IfcModel, source_id)
            if model is None or model.status != WAITING:
                return
            building = (
                await session.execute(
                    select(Building).where(
                        Building.graph_node_id == model.building_node_id,
                        Building.is_active.is_(True),
                    )
                )
            ).scalar_one_or_none()
            if building is None:
                # Said once when the model arrives; later looks only at debug level.
                logger.log(
                    logging.DEBUG if retry else logging.INFO,
                    "IFC model %s waits for building %s",
                    model.file_name,
                    model.building_node_id,
                )
                return
            previous_status = building.geometry_status
            building.geometry_status = "converting"
            await session.commit()
            bucket, key, name = model.bucket, model.object_key, model.file_name
            lat, lon = building.lat, building.lon

        try:
            content = await asyncio.to_thread(self.store.read, bucket, key)
        except Exception as error:  # noqa: BLE001 - an outage or a gone object is no broken model
            if _is_gone(error):
                # The IFC Importer drops a version once a newer one is announced, so a replay
                # meets superseded models whose object is gone. Says nothing about the building.
                await self._settle(source_id, SUPERSEDED, f"{key} is gone", previous_status)
            else:
                logger.warning("Could not download %s, trying again later: %s", name, error)
                await self._settle(source_id, WAITING, f"download: {error}", previous_status)
                self._retry_later()
            return
        self._failures = 0

        try:
            started = time.monotonic()
            imdf = await asyncio.to_thread(self.converter, content, lat, lon)
            units = len((imdf.get("unit") or {}).get("features", []))
            if units == 0:
                raise ValueError("the model has no spaces with geometry")
            logger.info("Converted %s: %d spaces in %.1fs", name, units, time.monotonic() - started)
        except Exception as error:  # noqa: BLE001 - a broken model must not stop the consumer
            await self._fail(source_id, f"{type(error).__name__}: {error}")
            return

        async with self.session_factory() as session:
            model = await session.get(IfcModel, source_id)
            if model is None or (model.bucket, model.object_key) != (bucket, key):
                # Withdrawn or replaced while converting: a newer version is converted next.
                return
            building = (
                await session.execute(
                    select(Building).where(Building.graph_node_id == model.building_node_id)
                )
            ).scalar_one()
            building.imdf_data = imdf
            building.imdf_source_id = source_id
            building.geometry_status, building.geometry_error = READY, None
            model.status, model.error = READY, None
            others = await session.execute(
                select(IfcModel).where(
                    IfcModel.building_node_id == model.building_node_id,
                    IfcModel.import_source_id != source_id,
                    IfcModel.status == READY,
                )
            )
            for other in others.scalars():
                other.status = SUPERSEDED
            await session.flush()
            await link_geometry(session, building)
            await session.commit()

    async def _settle(
        self, source_id: str, status: str, error: str, building_status: str | None
    ) -> None:
        """Ends a conversion that never started: the model gets ``status``, the building gets
        back the geometry status it had before."""
        async with self.session_factory() as session:
            model = await session.get(IfcModel, source_id)
            if model is None:
                return
            model.status, model.error = status, error[:2000]
            building = (
                await session.execute(
                    select(Building).where(Building.graph_node_id == model.building_node_id)
                )
            ).scalar_one_or_none()
            if building is not None:
                building.geometry_status = building_status
            await session.commit()

    async def _fail(self, source_id: str, error: str) -> None:
        logger.error("IFC model %s could not be converted: %s", source_id, error)
        async with self.session_factory() as session:
            model = await session.get(IfcModel, source_id)
            if model is None:
                return
            model.status, model.error = FAILED, error[:2000]
            building = (
                await session.execute(
                    select(Building).where(Building.graph_node_id == model.building_node_id)
                )
            ).scalar_one_or_none()
            if building is not None:
                # The previous floor plan, if any, stays; the status says why it is not newer.
                building.geometry_status = FAILED
                building.geometry_error = f"{model.file_name}: {error}"[:2000]
            await session.commit()

    async def retry_waiting(self) -> None:
        async with self.session_factory() as session:
            waiting = (
                (
                    await session.execute(
                        select(IfcModel.import_source_id).where(IfcModel.status == WAITING)
                    )
                )
                .scalars()
                .all()
            )
        for source_id in waiting:
            await self.process(source_id, retry=True)
        await self.report()

    async def report(self) -> None:
        """The floorPlans stream: files that wait or convert, and floor plans that are ready.

        A file whose building this app does not show (another use case, or not projected yet)
        is not counted as pending: nothing is to be done for it, and the snackbar would never
        close."""
        async with self.session_factory() as session:
            counts = dict(
                (
                    await session.execute(
                        select(IfcModel.status, func.count()).group_by(IfcModel.status)
                    )
                ).all()
            )
            pending = await session.scalar(
                select(func.count())
                .select_from(IfcModel)
                .join(Building, Building.graph_node_id == IfcModel.building_node_id)
                .where(IfcModel.status == WAITING, Building.is_active.is_(True))
            )
        self.progress.set(
            STREAM,
            pending=pending or 0,
            applied=counts.get(READY, 0),
            retrying=self._failures > 0,
        )

    # -- running ---------------------------------------------------------------------------------

    @property
    def wake_event(self) -> asyncio.Event:
        if self._wake is None:
            self._wake = asyncio.Event()
        return self._wake

    def wake(self) -> None:
        """Looks at the waiting files again: their building may exist now."""
        self.wake_event.set()

    async def on_state_saved(self) -> None:
        self.wake()

    def _retry_later(self) -> None:
        if self._retry is not None:
            return  # one pending retry covers every waiting file
        delay = self.RETRY_DELAYS_S[min(self._failures, len(self.RETRY_DELAYS_S) - 1)]
        self._failures += 1
        try:
            self._retry = asyncio.get_running_loop().call_later(delay, self._retry_now)
        except RuntimeError:  # no running loop (tests)
            pass

    def _retry_now(self) -> None:
        self._retry = None
        self.wake()

    async def run(self) -> None:
        """Converts what waits whenever woken."""
        while True:
            await self.wake_event.wait()
            self.wake_event.clear()
            try:
                await self.retry_waiting()
            except Exception:  # noqa: BLE001 - a database outage: try again on the next wake
                logger.exception("Could not look at the waiting IFC files")
                self._retry_later()


class IfcFileReader(ReplayReader):
    """Reads the IFC Importer's file topic from its first offset on every start.

    The files already converted stay as they are; once the topic has been read to its end, an
    upload the topic no longer holds is withdrawn - unless the read found no message at all (a
    lost topic never takes the floor plans away).

    Every file is taken, whatever use case it was uploaded through: the graph is one, and a
    building this app shows may have got its model through another use case. A file whose
    building is not shown just waits (see :meth:`IfcModelService.report`).
    """

    KIND = "ifcFiles"
    TOPIC = TOPIC

    def __init__(self, service: IfcModelService, **kwargs):
        super().__init__(**kwargs)
        self.service = service
        self._seen: set[str] = set()
        self._read_any = False
        self._swept = False

    async def on_read_started(self) -> None:
        self._seen, self._read_any, self._swept = set(), False, False

    async def apply(self, key: str, ce_type: str, value: bytes | None) -> None:
        self._read_any = True
        try:
            source_id = str(uuid.UUID(key))
        except ValueError:
            if value is None:
                return
            raise ValueError("the key is no upload id") from None
        if value is None:
            self._seen.discard(source_id)
            await self.service.on_withdrawn(source_id)
            return
        if ce_type != UPSERTED:
            return  # a newer contract version
        body = json.loads(value.decode("utf-8"))
        if not isinstance(body, dict):
            raise ValueError("the body is no object")
        if body.get("ImportSourceId") not in (None, key, source_id):
            raise ValueError(f"the body names upload {body.get('ImportSourceId')}")
        for required in ("BuildingNodeId", "Bucket", "ObjectKey"):
            if not body.get(required):
                raise ValueError(f"the body has no {required}")
        self._seen.add(source_id)
        await self.service.on_published({**body, "ImportSourceId": source_id})

    async def on_caught_up(self) -> None:
        if self._swept or not self._read_any:
            return
        self._swept = True
        for source_id in await self.service.known() - self._seen:
            await self.service.on_withdrawn(source_id)
        await self.service.report()
