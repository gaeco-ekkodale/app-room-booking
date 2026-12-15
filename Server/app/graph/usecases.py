# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Knows the use cases, and tells the state reader which state topics to read.

Reads ``ekkodale.gaeco.core-use-case.public.usecases`` (``Gaeco.UseCase``): ``UseCaseUpserted``
under the key ``<useCaseId>``; a tombstone deletes the use case. The use cases are learned here,
never by listing topics.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Callable

from .replay import ReplayReader

logger = logging.getLogger(__name__)

TOPIC = "ekkodale.gaeco.core-use-case.public.usecases"
UPSERTED = "UseCaseUpserted"


class UseCases:
    """The use cases read so far, with listeners for the ones that appear and go."""

    def __init__(self):
        self.names: dict[str, str] = {}
        self.upserted: list[Callable[[str], None]] = []
        self.deleted: list[Callable[[str], None]] = []
        #: Called once, when the topic has been read to its end the first time.
        self.caught_up: list[Callable[[], None]] = []
        self.is_caught_up = False

    def mark_caught_up(self) -> None:
        if not self.is_caught_up:
            self.is_caught_up = True
            for listener in self.caught_up:
                listener()

    def put(self, use_case_id: str, name: str) -> None:
        new = use_case_id not in self.names
        self.names[use_case_id] = name
        if new:
            for listener in self.upserted:
                listener(use_case_id)

    def remove(self, use_case_id: str) -> None:
        if self.names.pop(use_case_id, None) is not None:
            for listener in self.deleted:
                listener(use_case_id)


class UseCaseReader(ReplayReader):
    KIND = "useCases"
    TOPIC = TOPIC

    def __init__(self, use_cases: UseCases, **kwargs):
        super().__init__(**kwargs)
        self.use_cases = use_cases

    async def apply(self, key: str, ce_type: str, value: bytes | None) -> None:
        try:
            use_case_id = str(uuid.UUID(key))
        except ValueError:
            if value is None:
                return  # a tombstone of a key this contract does not know
            raise ValueError("the key is no use case id") from None
        if value is None:
            if use_case_id in self.use_cases.names:
                logger.info("Use case %s deleted", use_case_id)
            self.use_cases.remove(use_case_id)
            return
        if ce_type != UPSERTED:
            return  # a newer contract version
        body = json.loads(value.decode("utf-8"))
        if not isinstance(body, dict):
            raise ValueError("the body is no object")
        if body.get("UseCaseId") not in (None, key, use_case_id):
            raise ValueError(f"the body names use case {body.get('UseCaseId')}")
        self.use_cases.put(use_case_id, body.get("Name") or use_case_id)

    async def on_caught_up(self) -> None:
        self.use_cases.mark_caught_up()
