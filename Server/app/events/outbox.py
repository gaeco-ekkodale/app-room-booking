# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Transactional outbox: an event is stored with the change that caused it, and sent afterwards.

Writing to Kafka inside the request would either lose the event (broker away, request
committed) or announce a change that was rolled back. The row is added to the same session as
the change and committed with it; ``OutboxPublisher`` sends what is not published yet - at least
once, in creation order. The same pattern as the Ontology and Guideline services.

The topics belong to this app (``ekkodale.gaeco.app-room-booking.*``, the prefix its ACLs allow); it
creates them with one partition and corrects their settings at start. Messages follow the
platform's rules: CloudEvents headers (``ce_type`` names the event, ``ce_source`` is the client
``app-room-booking``), a PascalCase JSON body.

``ekkodale.gaeco.app-room-booking.public.spaces``, compacted, key = room/desk id,
``SpaceSettingsChanged``
    the full state of a room or desk whenever its effective settings change - released or
    locked by an admin, turned into an open-plan room, or gone from the building model
    (``IsActive`` false). The latest message per key is its current state.

``ekkodale.gaeco.app-room-booking.public.bookings``, ``cleanup.policy=delete`` (7 days),
key = room/desk id, ``BookingCreated`` / ``BookingChanged`` / ``BookingCancelled``
    where and when, never who: no user data leaves the service.

Both reference the graph (``GraphNodeId``, ``GlobalId``, ``BuildingGraphNodeId``, ``UseCaseId``),
so other apps need no RoomBooking ids.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import DateTime, Integer, String, Text, delete, event, select
from sqlalchemy.dialects.postgresql import JSON, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import Mapped, Session, mapped_column

from .. import kafka
from ..config import Settings, settings
from ..database import Base

logger = logging.getLogger(__name__)

SPACE_SETTINGS_CHANGED = "SpaceSettingsChanged"
BOOKING_CREATED = "BookingCreated"
BOOKING_CHANGED = "BookingChanged"
BOOKING_CANCELLED = "BookingCancelled"

#: The app's client id: its own topics start with ``ekkodale.gaeco.app-room-booking.``.
APP = "app-room-booking"
TOPIC_SPACES = f"ekkodale.gaeco.{APP}.public.spaces"
TOPIC_BOOKINGS = f"ekkodale.gaeco.{APP}.public.bookings"
_HOUR_MS = str(3600 * 1000)
TOPICS = {
    TOPIC_SPACES: {
        "cleanup.policy": "compact",
        "delete.retention.ms": str(7 * 24 * 3600 * 1000),
        "segment.ms": _HOUR_MS,
        "max.compaction.lag.ms": _HOUR_MS,
    },
    TOPIC_BOOKINGS: {"cleanup.policy": "delete", "retention.ms": str(7 * 24 * 3600 * 1000)},
}

#: Set when a session that enqueued an event commits; wakes the publisher.
_wake = asyncio.Event()


class OutboxEvent(Base):
    __tablename__ = "outbox_events"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    topic: Mapped[str] = mapped_column(String(255), nullable=False)
    key: Mapped[str] = mapped_column(String(255), nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC), index=True
    )
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


def enqueue(session: AsyncSession, topic: str, key: str, event_type: str, payload: dict) -> None:
    """Adds an event to the session; it is sent once the session commits."""
    # One moment for the payload's OccurredOn and the occurred_on header (created_at).
    now = datetime.now(UTC)
    session.add(
        OutboxEvent(
            topic=topic,
            key=key,
            event_type=event_type,
            payload={**payload, "OccurredOn": now.isoformat()},
            created_at=now,
        )
    )
    session.info["outbox"] = True


@event.listens_for(Session, "after_commit")
def _committed(session: Session) -> None:
    if session.info.pop("outbox", False):
        _wake.set()


@event.listens_for(Session, "after_rollback")
def _rolled_back(session: Session) -> None:
    session.info.pop("outbox", None)


class OutboxPublisher:
    """Sends committed outbox events in creation order and marks them published.

    It sends when woken: by the commit of a session that enqueued an event (:func:`enqueue`),
    at start, and after a failure with a growing pause. An idle service sends nothing and asks
    nothing.
    """

    BATCH = 100
    FLUSH_TIMEOUT_S = 10
    #: Shorter than the flush, so a round never leaves a message queued behind it (otherwise
    #: every round added one more copy). A timed-out message may still have reached the broker
    #: (librdkafka: possibly persisted), so a retry can send it once more - at least once.
    MESSAGE_TIMEOUT_MS = (FLUSH_TIMEOUT_S - 2) * 1000
    #: Published events stay this long for inspection, then they are removed.
    KEEP_PUBLISHED = timedelta(days=7)
    PRUNE_EVERY = timedelta(hours=1)
    RETRY_DELAYS_S = (1.0, 5.0, 15.0, 60.0)

    def __init__(self, session_factory, producer=None, config: Settings = settings, admin=None):
        if producer is None:
            from confluent_kafka import Producer

            producer = Producer(
                {
                    **kafka.login(config),
                    "client.id": kafka.group("events", config),
                    "enable.idempotence": True,
                    "message.timeout.ms": self.MESSAGE_TIMEOUT_MS,
                    "compression.type": "zstd",
                    "allow.auto.create.topics": False,
                }
            )
        self.producer = producer
        self.session_factory = session_factory
        self.source = config.keycloak_client_id or APP
        self._config = config
        self._admin = admin
        self._pruned_at: datetime | None = None

    async def publish_pending(self) -> int:
        """Sends one batch; returns how many were confirmed. Stops at the first failure so the
        order per key is kept - the rest goes out on the next round."""
        async with self.session_factory() as session:
            events = (
                (
                    await session.execute(
                        select(OutboxEvent)
                        .where(OutboxEvent.published_at.is_(None))
                        .order_by(OutboxEvent.created_at, OutboxEvent.id)
                        .limit(self.BATCH)
                    )
                )
                .scalars()
                .all()
            )
            sent = 0
            for entry in events:
                error = await asyncio.to_thread(self._send, entry)
                entry.attempts += 1
                if error:
                    entry.last_error = error[:2000]
                    logger.warning("Could not publish %s %s: %s", entry.event_type, entry.id, error)
                    await session.commit()
                    raise PublishFailed(error)
                entry.published_at = datetime.now(UTC)
                entry.last_error = None
                sent += 1
            await session.commit()
            return sent

    def _send(self, event: OutboxEvent) -> str | None:
        failures: list[str] = []

        def on_delivery(err, _message):
            if err is not None:
                failures.append(str(err))

        try:
            self.producer.produce(
                event.topic,
                key=event.key.encode("utf-8"),
                value=json.dumps(event.payload, ensure_ascii=False).encode("utf-8"),
                headers=[
                    ("ce_specversion", b"1.0"),
                    ("ce_type", event.event_type.encode("utf-8")),
                    ("ce_id", str(event.id).encode("utf-8")),
                    ("ce_source", self.source.encode("utf-8")),
                    ("ce_time", _rfc3339(event.created_at).encode("utf-8")),
                    ("content-type", b"application/json"),
                ],
                on_delivery=on_delivery,
            )
            undelivered = self.producer.flush(self.FLUSH_TIMEOUT_S)
        except Exception as error:  # noqa: BLE001
            return str(error)
        if failures:
            return "; ".join(failures)
        if undelivered:
            return f"{undelivered} message(s) not confirmed"
        return None

    async def prune(self) -> int:
        """Removes events published longer than KEEP_PUBLISHED ago; returns how many."""
        async with self.session_factory() as session:
            result = await session.execute(
                delete(OutboxEvent).where(
                    OutboxEvent.published_at < datetime.now(UTC) - self.KEEP_PUBLISHED
                )
            )
            await session.commit()
            return result.rowcount or 0

    def ensure_topics(self) -> None:
        """Creates the topics with their settings, or corrects the settings of existing ones."""
        from confluent_kafka import KafkaException
        from confluent_kafka.admin import (
            AdminClient,
            AlterConfigOpType,
            ConfigEntry,
            ConfigResource,
            NewTopic,
            ResourceType,
        )

        admin = self._admin or AdminClient(kafka.login(self._config))
        futures = admin.create_topics(
            [
                NewTopic(t, num_partitions=1, replication_factor=-1, config=c)
                for t, c in TOPICS.items()
            ]
        )
        for topic, future in futures.items():
            try:
                future.result(timeout=30)
                logger.info("Created %s", topic)
            except KafkaException as exception:
                if exception.args[0].name() != "TOPIC_ALREADY_EXISTS":
                    raise
                resource = ConfigResource(
                    ResourceType.TOPIC,
                    topic,
                    incremental_configs=[
                        ConfigEntry(name, value, incremental_operation=AlterConfigOpType.SET)
                        for name, value in TOPICS[topic].items()
                    ],
                )
                for result in admin.incremental_alter_configs([resource]).values():
                    result.result(timeout=30)

    async def run(self) -> None:
        logger.info("Outbox publisher started")
        failures = 0
        topics_ready = False
        try:
            while True:
                try:
                    if not topics_ready:
                        await asyncio.to_thread(self.ensure_topics)
                        topics_ready = True
                    while await self.publish_pending() == OutboxPublisher.BATCH:
                        pass  # a full batch: more may wait
                    now = datetime.now(UTC)
                    if self._pruned_at is None or now - self._pruned_at >= self.PRUNE_EVERY:
                        self._pruned_at = now
                        await self.prune()
                    failures = 0
                    await _wake.wait()
                    _wake.clear()
                except Exception as error:  # noqa: BLE001 - the broker or the database is away
                    delay = self.RETRY_DELAYS_S[min(failures, len(self.RETRY_DELAYS_S) - 1)]
                    failures += 1
                    if not isinstance(error, PublishFailed):
                        logger.warning(
                            "Outbox publisher failed, trying again in %ss: %s", delay, error
                        )
                    await asyncio.sleep(delay)
        except asyncio.CancelledError:
            logger.info("Outbox publisher cancelled")


class PublishFailed(Exception):
    """An event could not be sent; it stays and is sent again."""


def _rfc3339(moment: datetime) -> str:
    moment = (moment if moment.tzinfo else moment.replace(tzinfo=UTC)).astimezone(UTC)
    return moment.isoformat(timespec="milliseconds").replace("+00:00", "Z")
