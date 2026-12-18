# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""The loop of a reader that reads a compacted topic from its first offset on every start.

For small topics whose current state is cheap to read again: the use cases and the IFC files.
They store no read position. Partition 0 is assigned directly and read with ``read_committed``;
the end of the committed data (``PARTITION_EOF``) is where the reader has caught up, and only
then may an absence count (the catch-up rule). Messages follow the contract: ``ce_type`` says
what a value is, an empty value is a tombstone whatever its type, the key is the identity, and
what is unknown or unreadable is skipped and logged.

A missing topic is looked for again after 1, 2, 4 ... up to 60 s. Any other failure restarts the
reader from the first offset after a growing pause.
"""

from __future__ import annotations

import asyncio
import logging
import time

from .. import kafka
from ..kafka_log import KafkaConnectionLog
from ..progress import ProgressBoard, board

logger = logging.getLogger(__name__)


class MissingTopic(Exception):
    """The topic does not exist (yet)."""


class ReplayReader:
    """Reads one compacted topic from its first offset. Subclasses say what a message means."""

    #: What the topic carries: the consumer group's purpose and the progress stream.
    KIND: str
    TOPIC: str
    MAX_BACKOFF_S = 60.0
    BATCH_SIZE = 500

    def __init__(self, consumer_factory=None, progress: ProgressBoard = board):
        self._consumer_factory = consumer_factory
        self.progress = progress
        self.last_error: str | None = None
        self.connection = KafkaConnectionLog(logger, kafka.group(self.KIND))

    # -- what a subclass decides ---------------------------------------------------------------

    async def apply(self, key: str, ce_type: str, value: bytes | None) -> None:
        """Applies one message; ``value`` is ``None`` for a tombstone. Raise ValueError to skip."""
        raise NotImplementedError

    async def on_read_started(self) -> None:
        """Called before every read from the first offset."""

    async def on_caught_up(self) -> None:
        """Called each time the reader reaches the end of the committed data."""

    # -- the loop ------------------------------------------------------------------------------

    def create_consumer(self):
        if self._consumer_factory is not None:
            return self._consumer_factory()
        from confluent_kafka import Consumer

        return Consumer({**kafka.reader_config(self.KIND), **self.connection.settings()})

    async def consume(self) -> None:
        delay = 1.0
        while True:
            started = time.monotonic()
            try:
                await self._read()
                delay = 1.0
            except asyncio.CancelledError:
                raise
            except MissingTopic:
                logger.debug("%s does not exist yet; looking again in %ss", self.TOPIC, delay)
                await self.on_caught_up()  # nothing to catch up with
            except Exception as error:  # noqa: BLE001 - every failure restarts the reader
                self.last_error = str(error)
                self.progress.set(self.KIND, retrying=True)
                logger.warning("%s reader restarts in %ss: %s", self.KIND, delay, error)
            if time.monotonic() - started > self.MAX_BACKOFF_S:
                delay = 1.0
            await asyncio.sleep(delay)
            delay = min(delay * 2, self.MAX_BACKOFF_S)

    async def _read(self) -> None:
        from confluent_kafka import OFFSET_BEGINNING, KafkaError, KafkaException, TopicPartition

        gone = kafka.gone_errors()
        consumer = self.create_consumer()
        try:
            consumer.assign([TopicPartition(self.TOPIC, 0, OFFSET_BEGINNING)])
            await self.on_read_started()
            while True:
                messages = await asyncio.to_thread(consumer.consume, self.BATCH_SIZE, 1.0)
                if messages:
                    self.connection.reachable()
                for message in messages:
                    error = message.error()
                    if error is None:
                        await self._apply(message)
                        continue
                    if error.code() == KafkaError._PARTITION_EOF:
                        self.last_error = None
                        self._report(message.offset(), message.offset())
                        await self.on_caught_up()
                        continue
                    if error.code() in gone:
                        raise MissingTopic(str(error))
                    raise KafkaException(error)
                if messages:
                    last = messages[-1]
                    _first, end = consumer.get_watermark_offsets(
                        TopicPartition(self.TOPIC, 0), cached=True
                    )
                    self._report(last.offset() + 1, end)
        finally:
            await asyncio.to_thread(consumer.close)

    def _report(self, position: int, end: int) -> None:
        self.progress.topic(self.KIND, self.TOPIC, position, max(end, position), False)
        self.progress.set(self.KIND, retrying=False)

    async def _apply(self, message) -> None:
        key = (message.key() or b"").decode("utf-8", errors="replace")
        ce_type = kafka.header(message, "ce_type")
        try:
            await self.apply(key, ce_type, message.value())
        # ValueError covers a body that is no JSON or no UTF-8, or one that names another id than
        # its key; AttributeError and TypeError a body of the wrong shape.
        except (ValueError, AttributeError, TypeError) as exception:
            logger.error(
                "Skipping %s @%s (%s, key %s): %s",
                self.TOPIC,
                message.offset(),
                ce_type or "no ce_type",
                key,
                exception,
            )
