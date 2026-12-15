# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""The use cases assigned to this app in PlatformConfig.

An assignment is a Kafka ACL: the client ``app-room-booking`` may read the use case's state topic
``ekkodale.gaeco.graph.public.<useCaseId>.current``. The broker leaves topics a client may not
read out of its metadata, so the assigned use cases are the state topics this app's own login
sees. A broker without authorization shows every topic.

Asked on demand only, with a short-lived admin client, and kept for a few seconds: nothing asks
while the service is idle.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Callable, Iterable

from .. import kafka

PREFIX = "ekkodale.gaeco.graph.public."
SUFFIX = ".current"


def parse_state_topic(topic: str) -> str | None:
    """The use case id of a state topic, or ``None`` for any other topic."""
    if not (topic.startswith(PREFIX) and topic.endswith(SUFFIX)):
        return None
    try:
        return str(uuid.UUID(topic[len(PREFIX) : -len(SUFFIX)]))
    except ValueError:
        return None


def list_topics() -> Iterable[str]:
    """The topic names in the metadata this app's login gets."""
    from confluent_kafka.admin import AdminClient

    return list(AdminClient(kafka.login()).list_topics(timeout=10).topics)


class AssignedUseCases:
    """The ids of the assigned use cases, from the broker's metadata."""

    TTL_S = 5.0

    def __init__(self, topics: Callable[[], Iterable[str]] = list_topics):
        self._topics = topics
        self._ids: frozenset[str] | None = None
        self._at = 0.0
        self._lock = asyncio.Lock()

    async def get(self) -> frozenset[str]:
        """The assigned use case ids.

        Raises:
            Exception: The broker could not be asked.
        """
        async with self._lock:
            if self._ids is None or time.monotonic() - self._at > self.TTL_S:
                names = await asyncio.to_thread(self._topics)
                self._ids = frozenset(
                    use_case_id
                    for use_case_id in map(parse_state_topic, names)
                    if use_case_id is not None
                )
                self._at = time.monotonic()
            return self._ids


assigned = AssignedUseCases()
