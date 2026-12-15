# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""What the service works on, per stream, for the progress hub (``/hubs/progress``).

Streams:

``useCases``, ``graph``, ``ifcFiles``
    The topics read. ``pending`` is end offset - saved position (0 when caught up), ``applied``
    the saved position; ``graph`` sums the state topics of all use cases.
``floorPlans``
    IFC models converted to floor plans: ``pending`` waits or converts, ``applied`` is done.

Every change sets :attr:`ProgressBoard.changed`, which wakes the hub's sender; nothing polls.
"""

from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass, field


@dataclass
class Stream:
    source: str
    pending: int = 0
    applied: int = 0
    subjectId: str | None = None  # noqa: N815 - the hub's wire name
    retrying: bool = False
    rereading: bool = False


@dataclass
class _Topic:
    pending: int = 0
    applied: int = 0
    rereading: bool = False


@dataclass
class ProgressBoard:
    streams: dict[str, Stream] = field(default_factory=dict)
    _topics: dict[str, dict[str, _Topic]] = field(default_factory=dict)
    _changed: asyncio.Event | None = None

    @property
    def changed(self) -> asyncio.Event:
        if self._changed is None:
            self._changed = asyncio.Event()
        return self._changed

    def snapshot(self) -> list[dict]:
        return [asdict(stream) for stream in self.streams.values()]

    def set(self, source: str, **values) -> None:
        stream = self.streams.setdefault(source, Stream(source))
        updated = Stream(**{**asdict(stream), **values})
        if updated != stream:
            self.streams[source] = updated
            self._notify()

    def topic(self, source: str, topic: str, position: int, end: int, rereading: bool) -> None:
        """The read position of one topic of a stream; the stream shows their sum."""
        self._topics.setdefault(source, {})[topic] = _Topic(
            max(end - position, 0), position, rereading
        )
        self._sum(source)

    def forget_topic(self, source: str, topic: str) -> None:
        if self._topics.get(source, {}).pop(topic, None) is not None:
            self._sum(source)

    def _sum(self, source: str) -> None:
        topics = self._topics.get(source, {}).values()
        self.set(
            source,
            pending=sum(t.pending for t in topics),
            applied=sum(t.applied for t in topics),
            rereading=any(t.rereading for t in topics),
        )

    def _notify(self) -> None:
        try:
            self.changed.set()
        except RuntimeError:  # no running loop (tests without one)
            pass


board = ProgressBoard()
