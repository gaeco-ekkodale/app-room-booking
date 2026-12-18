# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Reads the state topic of every use case into the projection.

One state topic per use case, ``ekkodale.gaeco.graph.public.<useCaseId>.current``, written by the
event router alone. Which use cases exist comes from app.graph.usecases; only the ones assigned to
this app (app.graph.assigned) are read. A use case that is no longer assigned is hidden: its rows
and position stay, the merged graph leaves them out, and once it is assigned again its reader
resumes at the saved position. Its rows go only when the use case is deleted. Assignments made
later are picked up on demand (:meth:`GraphStateReader.sync`), never by polling.

A Robust reader (EventRouter ``docs/developer/06-contract.md``, section 6): the position, the
topic id and a generation are saved with the data, in one transaction, and only if the position
is still the one the chunk started from. When it starts reading a topic it resumes only if the
topic id matches, the position lies inside the partition and no unread message is older than the
topic's ``delete.retention.ms``; otherwise it rebuilds from the first offset under a new
generation, keeping the old rows until the end of the committed data. An empty topic never
replaces data.
Any failure restarts the reader of that use case after 1, 2, 4 ... up to 60 s.

Each saved chunk updates the merged graph (``graph_nodes``, ``graph_relations``) for the keys it
changed and hands only what really changed to the projector, in the same transaction.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass

from sqlalchemy import delete, func, select, tuple_, update

from .. import kafka
from ..kafka_log import KafkaConnectionLog
from ..progress import ProgressBoard, board
from .assigned import AssignedUseCases
from .assigned import assigned as assigned_use_cases
from .models import GraphNode, GraphRelation, StateCheckpoint, StateNode, StateRelation
from .projector import (
    Change,
    GraphProjector,
    NodeDeleted,
    NodeUpserted,
    RelationChanged,
)
from .usecases import UseCases

logger = logging.getLogger(__name__)

NODE_UPSERTED = "NodeUpserted"
RELATION_UPSERTED = "RelationUpserted"
STREAM = "graph"
#: How many keys one statement names at most.
_BLOCK = 500


def state_topic(use_case_id: str) -> str:
    return f"ekkodale.gaeco.graph.public.{use_case_id}.current"


# -- messages ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class NodeEntry:
    node_id: str
    classification: str
    active: bool
    values: dict[str, str | None]


@dataclass(frozen=True)
class RelationEntry:
    subject: str
    predicate: str
    object: str


#: The last message per key of a chunk: an entry, or ``None`` for a tombstone.
Chunk = dict[str, NodeEntry | RelationEntry | None]


def take(chunk: Chunk, key: str, ce_type: str, value: bytes | None) -> None:
    """Adds one message to the chunk, the last per key counting.

    Raises:
        ValueError: The message is malformed; it is skipped and logged.
    """
    parts = kafka.key_parts(key)
    is_node = len(parts) == 2 and parts[0] == "node" and bool(parts[1])
    is_relation = len(parts) == 4 and parts[0] == "rel" and all(parts[1:])
    if value is None:
        if is_node or is_relation:
            chunk[key] = None
        return  # batch/... and keys of a newer contract version
    if ce_type not in (NODE_UPSERTED, RELATION_UPSERTED):
        return  # BatchApplied is for the writer of a batch; the rest is newer
    if (ce_type == NODE_UPSERTED) != is_node or (ce_type == RELATION_UPSERTED) != is_relation:
        raise ValueError(f"the key is no key of {ce_type}")
    body = json.loads(value.decode("utf-8"))
    if not isinstance(body, dict):
        raise ValueError("the body is no object")
    if is_node:
        if body.get("NodeId") not in (None, parts[1]):
            raise ValueError(f"the body names node {body.get('NodeId')}")
        if not body.get("Classification") or not body.get("Status"):
            raise ValueError("a node without Classification or Status")
        values = body.get("Values") or {}
        if not isinstance(values, dict):
            raise ValueError("Values is no object")
        chunk[key] = NodeEntry(
            parts[1],
            body["Classification"],
            body["Status"] == "Active",
            {str(k): (None if v is None else str(v)) for k, v in values.items()},
        )
    else:
        chunk[key] = RelationEntry(parts[1], parts[2], parts[3])


# -- the database ----------------------------------------------------------------------------------


def _insert(session, table):
    if session.get_bind().dialect.name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    return insert(table)


def _hidden_use_cases():
    """The use cases the merged graph leaves out."""
    return select(StateCheckpoint.use_case_id).where(StateCheckpoint.hidden.is_(True))


def _blocks(items: Iterable) -> Iterable[list]:
    items = list(items)
    for start in range(0, len(items), _BLOCK):
        yield items[start : start + _BLOCK]


class PositionMoved(Exception):
    """Another reader moved the saved position: the chunk was rolled back."""


class StateStore:
    """The state tables of the use cases and the merged graph, written a chunk at a time."""

    def __init__(self, session_factory, projector: GraphProjector | None = None):
        self.session_factory = session_factory
        self.projector = projector or GraphProjector()
        self.vocabulary = self.projector.vocabulary
        # One writer at a time: the readers of two use cases may touch the same building.
        self._lock = asyncio.Lock()

    def keeps_node(self, entry: NodeEntry) -> bool:
        return entry.active and self.vocabulary.kind(entry.classification) is not None

    def keeps_relation(self, entry: RelationEntry) -> bool:
        return entry.predicate.lower() in self.vocabulary.predicates

    async def checkpoint(self, topic: str) -> StateCheckpoint | None:
        async with self.session_factory() as session:
            return await session.get(StateCheckpoint, topic)

    async def known_use_cases(self) -> set[str]:
        async with self.session_factory() as session:
            found: set[str] = set()
            for column in (
                StateCheckpoint.use_case_id,
                StateNode.use_case_id,
                StateRelation.use_case_id,
            ):
                found |= set((await session.execute(select(column).distinct())).scalars())
            return found

    async def has_data(self, use_case_id: str) -> bool:
        async with self.session_factory() as session:
            for model in (StateNode, StateRelation):
                row = await session.execute(
                    select(model.use_case_id).where(model.use_case_id == use_case_id).limit(1)
                )
                if row.first() is not None:
                    return True
        return False

    async def begin_rebuild(self, use_case_id: str, topic: str, first: int, topic_id: str) -> int:
        """Starts reading the topic again under a new generation. The rows stay until the sweep."""
        async with self.session_factory() as session:
            highest = 0
            for model in (StateNode, StateRelation):
                found = await session.scalar(
                    select(func.max(model.generation)).where(model.use_case_id == use_case_id)
                )
                highest = max(highest, found or 0)
            checkpoint = await session.get(StateCheckpoint, topic)
            generation = max(highest, checkpoint.generation if checkpoint else 0) + 1
            if checkpoint is None:
                session.add(
                    StateCheckpoint(
                        topic=topic,
                        use_case_id=use_case_id,
                        next_offset=first,
                        topic_id=topic_id,
                        generation=generation,
                        rebuilding=True,
                    )
                )
            else:
                checkpoint.next_offset, checkpoint.topic_id = first, topic_id
                checkpoint.generation, checkpoint.rebuilding = generation, True
            await session.commit()
            return generation

    async def save(
        self, use_case_id: str, topic: str, chunk: Chunk, start: int, position: int, generation: int
    ) -> None:
        """Applies a chunk and moves the position in one transaction.

        Raises:
            PositionMoved: The saved position is no longer *start*; nothing was applied.
        """
        async with self._lock, self.session_factory() as session:
            nodes, relations = await self._apply(session, use_case_id, chunk, generation)
            moved = await session.execute(
                update(StateCheckpoint)
                .where(StateCheckpoint.topic == topic, StateCheckpoint.next_offset == start)
                .values(next_offset=position)
            )
            if moved.rowcount != 1:
                await session.rollback()
                raise PositionMoved(f"another reader moved the position of {topic}")
            await self._merge(session, nodes, relations)
            await session.commit()

    async def sweep(self, use_case_id: str, topic: str, generation: int) -> None:
        """Ends a rebuild: deletes what the topic no longer holds."""
        async with self._lock, self.session_factory() as session:
            nodes = set(
                (
                    await session.execute(
                        select(StateNode.node_id).where(
                            StateNode.use_case_id == use_case_id,
                            StateNode.generation < generation,
                        )
                    )
                ).scalars()
            )
            relations = {
                tuple(row)
                for row in await session.execute(
                    select(
                        StateRelation.subject_id, StateRelation.predicate, StateRelation.object_id
                    ).where(
                        StateRelation.use_case_id == use_case_id,
                        StateRelation.generation < generation,
                    )
                )
            }
            for model in (StateNode, StateRelation):
                await session.execute(
                    delete(model).where(
                        model.use_case_id == use_case_id, model.generation < generation
                    )
                )
            await session.execute(
                update(StateCheckpoint)
                .where(StateCheckpoint.topic == topic)
                .values(rebuilding=False)
            )
            await self._merge(session, nodes, relations)
            await session.commit()

    async def set_hidden(self, use_case_id: str, hidden: bool) -> bool:
        """Hides a use case from the merged graph, or shows it again; its rows and position stay.
        Returns whether that changed anything."""
        async with self._lock, self.session_factory() as session:
            changed = await session.execute(
                update(StateCheckpoint)
                .where(StateCheckpoint.use_case_id == use_case_id, StateCheckpoint.hidden != hidden)
                .values(hidden=hidden)
            )
            if changed.rowcount == 0:
                return False
            await self._merge(session, *await self._keys(session, use_case_id))
            await session.commit()
            return True

    async def forget(self, use_case_id: str) -> None:
        """Deletes everything of a use case that was deleted."""
        async with self._lock, self.session_factory() as session:
            nodes, relations = await self._keys(session, use_case_id)
            for model in (StateNode, StateRelation):
                await session.execute(delete(model).where(model.use_case_id == use_case_id))
            await session.execute(
                delete(StateCheckpoint).where(StateCheckpoint.use_case_id == use_case_id)
            )
            await self._merge(session, nodes, relations)
            await session.commit()

    @staticmethod
    async def _keys(session, use_case_id: str) -> tuple[set[str], set[tuple[str, str, str]]]:
        """The node ids and relations stored for a use case."""
        nodes = set(
            (
                await session.execute(
                    select(StateNode.node_id).where(StateNode.use_case_id == use_case_id)
                )
            ).scalars()
        )
        relations = {
            tuple(row)
            for row in await session.execute(
                select(
                    StateRelation.subject_id, StateRelation.predicate, StateRelation.object_id
                ).where(StateRelation.use_case_id == use_case_id)
            )
        }
        return nodes, relations

    async def _apply(
        self, session, use_case_id: str, chunk: Chunk, generation: int
    ) -> tuple[set[str], set[tuple[str, str, str]]]:
        """Writes a chunk into the state tables; returns the node ids and relations it names."""
        kept_nodes, dropped_nodes = [], []
        kept_relations, dropped_relations = [], []
        for key, entry in chunk.items():
            if isinstance(entry, NodeEntry):
                if self.keeps_node(entry):
                    kept_nodes.append(
                        {
                            "use_case_id": use_case_id,
                            "node_id": entry.node_id,
                            "classification": entry.classification,
                            "values": entry.values,
                            "generation": generation,
                        }
                    )
                else:
                    dropped_nodes.append(entry.node_id)
            elif isinstance(entry, RelationEntry):
                if self.keeps_relation(entry):
                    kept_relations.append(
                        {
                            "use_case_id": use_case_id,
                            "subject_id": entry.subject,
                            "predicate": entry.predicate.lower(),
                            "object_id": entry.object,
                            "generation": generation,
                        }
                    )
            else:
                parts = kafka.key_parts(key)
                if parts[0] == "node":
                    dropped_nodes.append(parts[1])
                else:
                    dropped_relations.append((parts[1], parts[2].lower(), parts[3]))

        for block in _blocks(dropped_nodes):
            await session.execute(
                delete(StateNode).where(
                    StateNode.use_case_id == use_case_id, StateNode.node_id.in_(block)
                )
            )
        for block in _blocks(kept_nodes):
            statement = _insert(session, StateNode)
            await session.execute(
                statement.values(block).on_conflict_do_update(
                    index_elements=["use_case_id", "node_id"],
                    set_={
                        "classification": statement.excluded.classification,
                        "values": statement.excluded["values"],
                        "generation": statement.excluded.generation,
                    },
                )
            )
        for block in _blocks(dropped_relations):
            await session.execute(
                delete(StateRelation).where(
                    StateRelation.use_case_id == use_case_id,
                    tuple_(
                        StateRelation.subject_id, StateRelation.predicate, StateRelation.object_id
                    ).in_(block),
                )
            )
        for block in _blocks(kept_relations):
            statement = _insert(session, StateRelation)
            await session.execute(
                statement.values(block).on_conflict_do_update(
                    index_elements=["use_case_id", "subject_id", "predicate", "object_id"],
                    set_={"generation": statement.excluded.generation},
                )
            )
        nodes = {row["node_id"] for row in kept_nodes} | set(dropped_nodes)
        relations = {
            (row["subject_id"], row["predicate"], row["object_id"]) for row in kept_relations
        } | set(dropped_relations)
        return nodes, relations

    async def _merge(
        self, session, node_ids: set[str], relations: set[tuple[str, str, str]]
    ) -> None:
        """Brings the merged graph in line with the state tables of the use cases that are not
        hidden, for the given keys, and hands what changed in it to the projector."""
        changes: list[Change] = []
        for block in _blocks(node_ids):
            states: dict[str, list[StateNode]] = {}
            rows = await session.execute(
                select(StateNode)
                .where(
                    StateNode.node_id.in_(block),
                    StateNode.use_case_id.not_in(_hidden_use_cases()),
                )
                .order_by(StateNode.node_id, StateNode.use_case_id)
            )
            for row in rows.scalars():
                states.setdefault(row.node_id, []).append(row)
            held = {
                n.id: n
                for n in (
                    await session.execute(select(GraphNode).where(GraphNode.id.in_(block)))
                ).scalars()
            }
            for node_id in block:
                rows_of_node = states.get(node_id)
                if not rows_of_node:
                    if node_id in held:
                        changes.append(NodeDeleted(node_id))
                    continue
                values: dict[str, str] = {}
                for row in rows_of_node:
                    for uri, value in (row.values or {}).items():
                        if value is not None:
                            values.setdefault(uri.lower(), value)
                first = rows_of_node[0]
                node = held.get(node_id)
                if (
                    node is None
                    or node.classification != first.classification
                    or node.use_case_id != first.use_case_id
                    or (node.properties or {}) != values
                ):
                    changes.append(
                        NodeUpserted(node_id, first.classification, values, first.use_case_id)
                    )
        for block in _blocks(relations):
            key = tuple_(StateRelation.subject_id, StateRelation.predicate, StateRelation.object_id)
            present = {
                tuple(row)
                for row in await session.execute(
                    select(
                        StateRelation.subject_id, StateRelation.predicate, StateRelation.object_id
                    )
                    .where(key.in_(block), StateRelation.use_case_id.not_in(_hidden_use_cases()))
                    .distinct()
                )
            }
            merged_key = tuple_(
                GraphRelation.subject_id, GraphRelation.predicate, GraphRelation.object_id
            )
            merged = {
                tuple(row)
                for row in await session.execute(
                    select(
                        GraphRelation.subject_id, GraphRelation.predicate, GraphRelation.object_id
                    ).where(merged_key.in_(block))
                )
            }
            for subject, predicate, obj in block:
                exists = (subject, predicate, obj) in present
                if exists != ((subject, predicate, obj) in merged):
                    changes.append(RelationChanged(subject, predicate, obj, deleted=not exists))
        if changes:
            await self.projector.apply_changes(session, changes)


# -- the broker ------------------------------------------------------------------------------------


class TopicMissing(Exception):
    """The state topic does not exist (yet)."""


@dataclass(frozen=True)
class TopicInfo:
    topic_id: str
    #: ``delete.retention.ms``, or ``None`` when it cannot be read.
    delete_retention_ms: int | None


def describe_topic(topic: str) -> TopicInfo:
    """The topic id and ``delete.retention.ms``, asked once when a reader starts the topic.

    confluent-kafka for Python has no admin API on a consumer's connection, so a short-lived
    admin client asks before the consumer fetches.
    """
    from confluent_kafka import KafkaException, TopicCollection
    from confluent_kafka.admin import AdminClient, ConfigResource, ResourceType

    admin = AdminClient(kafka.login())
    try:
        description = admin.describe_topics(TopicCollection([topic]))[topic].result(timeout=30)
    except KafkaException as exception:
        if exception.args[0].code() in kafka.gone_errors():
            raise TopicMissing(str(exception)) from exception
        raise
    retention = None
    try:
        configs = admin.describe_configs([ConfigResource(ResourceType.TOPIC, topic)])
        retention = int(
            next(iter(configs.values())).result(timeout=30)["delete.retention.ms"].value
        )
    except Exception as exception:  # noqa: BLE001 - the check is skipped, not the read
        logger.warning(
            "Could not read delete.retention.ms of %s, the age check is skipped: %s",
            topic,
            exception,
        )
    return TopicInfo(str(description.topic_id), retention)


class GraphStateReader:
    """Reads the state topic of every assigned use case, one reader per use case."""

    MAX_BACKOFF_S = 60.0
    #: How many messages one fetch hands over at most; also the chunk size.
    BATCH_SIZE = 2000

    def __init__(
        self,
        session_factory,
        use_cases: UseCases,
        store: StateStore | None = None,
        consumer_factory: Callable[[dict], object] | None = None,
        describe: Callable[[str], TopicInfo] = describe_topic,
        on_saved: Callable[[], Awaitable[None]] | None = None,
        progress: ProgressBoard = board,
        assigned: AssignedUseCases = assigned_use_cases,
    ):
        self.store = store or StateStore(session_factory)
        self.use_cases = use_cases
        self.assigned = assigned
        self._consumer_factory = consumer_factory
        self._describe = describe
        self._on_saved = on_saved
        self.progress = progress
        self._tasks: dict[str, asyncio.Task] = {}
        self.last_errors: dict[str, str] = {}

    async def consume(self) -> None:
        """Follows the use cases until cancelled."""
        self.use_cases.upserted.append(self._start)
        self.use_cases.deleted.append(self._stop)
        self.use_cases.caught_up.append(self._forget_unknown)
        for use_case_id in list(self.use_cases.names):
            self._start(use_case_id)
        if self.use_cases.is_caught_up:
            self._forget_unknown()
        try:
            await asyncio.Event().wait()
        finally:
            for task in self._tasks.values():
                task.cancel()
            await asyncio.gather(*self._tasks.values(), return_exceptions=True)

    async def sync(self) -> frozenset[str]:
        """Starts the readers of use cases assigned since; returns the assigned ids.

        Raises:
            Exception: The broker could not be asked.
        """
        assigned = await self.assigned.get()
        for use_case_id in list(self.use_cases.names):
            if use_case_id in assigned:
                self._start(use_case_id)
        return assigned

    def _start(self, use_case_id: str) -> None:
        if use_case_id not in self._tasks:
            self._tasks[use_case_id] = asyncio.get_running_loop().create_task(
                self._follow(use_case_id)
            )

    def _stop(self, use_case_id: str) -> None:
        task = self._tasks.pop(use_case_id, None)

        async def stop_and_forget():
            if task is not None:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            self.progress.forget_topic(STREAM, state_topic(use_case_id))
            await self.store.forget(use_case_id)
            await self._saved()
            logger.info("Use case %s deleted; its buildings are gone", use_case_id)

        asyncio.get_running_loop().create_task(stop_and_forget())

    def _forget_unknown(self) -> None:
        """Once the use cases are known: drops what is stored of use cases that are gone."""

        async def forget():
            for use_case_id in await self.store.known_use_cases():
                if use_case_id not in self.use_cases.names:
                    await self.store.forget(use_case_id)
                    logger.info("Dropped the state of use case %s", use_case_id)
            await self._saved()

        asyncio.get_running_loop().create_task(forget())

    async def _saved(self) -> None:
        if self._on_saved is not None:
            await self._on_saved()

    async def _follow(self, use_case_id: str) -> None:
        """Reads one use case's topic, restarting with a growing delay, while it is assigned."""
        delay = 1.0
        while True:
            started = time.monotonic()
            try:
                if use_case_id not in await self.assigned.get():
                    break
                if await self.store.set_hidden(use_case_id, False):
                    await self._saved()
                    logger.info(
                        "Use case %s is assigned again; its buildings are back", use_case_id
                    )
                await self.read(use_case_id)
                delay = 1.0
            except asyncio.CancelledError:
                raise
            except TopicMissing:
                logger.debug(
                    "The state topic of %s is missing; looking again in %ss", use_case_id, delay
                )
            except Exception as exception:  # noqa: BLE001 - every failure restarts the reader
                self.last_errors[use_case_id] = str(exception)
                self.progress.set(STREAM, retrying=True)
                logger.warning(
                    "Reader of use case %s restarts in %ss: %s", use_case_id, delay, exception
                )
            if time.monotonic() - started > self.MAX_BACKOFF_S:
                delay = 1.0
            await asyncio.sleep(delay)
            delay = min(delay * 2, self.MAX_BACKOFF_S)
        if self._tasks.get(use_case_id) is asyncio.current_task():
            del self._tasks[use_case_id]
        await self._unassigned(use_case_id)

    async def _unassigned(self, use_case_id: str) -> None:
        """Hides a use case this app is not assigned to; its rows and position stay until it is
        deleted."""
        self.last_errors.pop(use_case_id, None)
        topic = state_topic(use_case_id)
        self.progress.forget_topic(STREAM, topic)
        self.progress.set(STREAM, retrying=bool(self.last_errors))
        if await self.store.set_hidden(use_case_id, True):
            await self._saved()
            logger.info(
                "Use case %s is no longer assigned to this app; its buildings are hidden",
                use_case_id,
            )
        else:
            logger.debug("Use case %s is not assigned to this app", use_case_id)

    def _create_consumer(self, settings_: dict):
        if self._consumer_factory is not None:
            return self._consumer_factory(settings_)
        from confluent_kafka import Consumer

        return Consumer(settings_)

    async def read(self, use_case_id: str) -> None:
        """Reads one topic until it is deleted or a failure ends the read."""
        from confluent_kafka import KafkaError, KafkaException, TopicPartition

        topic = state_topic(use_case_id)
        gone_codes = kafka.gone_errors()
        gone = []

        connection = KafkaConnectionLog(logger, f"{kafka.group('state')} {use_case_id}")

        def on_error(error):
            if error.code() in gone_codes:
                gone.append(error)  # a deleted topic is reported only here
            else:
                connection.on_error(error)

        consumer = self._create_consumer(
            {**kafka.reader_config("state"), **connection.settings(), "error_cb": on_error}
        )
        try:
            position, generation, rebuilding = await self._start_reading(
                consumer, use_case_id, topic
            )
            consumer.assign([TopicPartition(topic, 0, position)])
            saved, chunk, read_any = position, {}, False
            while not gone:
                messages = await asyncio.to_thread(consumer.consume, self.BATCH_SIZE, 1.0)
                if messages:
                    connection.reachable()
                for message in messages:
                    error = message.error()
                    if error is None:
                        read_any = True
                        position = message.offset() + 1
                        self._take(chunk, topic, message)
                        continue
                    if error.code() != KafkaError._PARTITION_EOF:
                        raise KafkaException(error)
                    # The end of the committed data: everything read is complete.
                    position = message.offset()
                    if position != saved:
                        await self._save(use_case_id, topic, chunk, saved, position, generation)
                        saved, chunk = position, {}
                    if rebuilding:
                        if not read_any and await self.store.has_data(use_case_id):
                            continue  # an empty topic never replaces data
                        await self.store.sweep(use_case_id, topic, generation)
                        await self._saved()
                        rebuilding = False
                        logger.info("Read the state of use case %s", use_case_id)
                    self.last_errors.pop(use_case_id, None)
                    self.progress.topic(STREAM, topic, position, position, False)
                    self.progress.set(STREAM, retrying=bool(self.last_errors))
                if position != saved:
                    await self._save(use_case_id, topic, chunk, saved, position, generation)
                    saved, chunk = position, {}
                    _first, end = consumer.get_watermark_offsets(
                        TopicPartition(topic, 0), cached=True
                    )
                    self.progress.topic(STREAM, topic, position, max(end, position), rebuilding)
        finally:
            await asyncio.to_thread(consumer.close)

    async def _save(self, use_case_id, topic, chunk, start, position, generation) -> None:
        await self.store.save(use_case_id, topic, chunk, start, position, generation)
        await self._saved()

    async def _start_reading(self, consumer, use_case_id: str, topic: str) -> tuple[int, int, bool]:
        """Resumes at the saved position, or rebuilds from the first offset."""
        from confluent_kafka import TopicPartition

        info = await asyncio.to_thread(self._describe, topic)
        first, end = await asyncio.to_thread(
            consumer.get_watermark_offsets, TopicPartition(topic, 0), 10
        )
        checkpoint = await self.store.checkpoint(topic)
        if (
            checkpoint is not None
            and checkpoint.topic_id == info.topic_id
            and first <= checkpoint.next_offset <= end
        ):
            if checkpoint.rebuilding:
                self.progress.topic(STREAM, topic, checkpoint.next_offset, end, True)
                return checkpoint.next_offset, checkpoint.generation, True
            if not await asyncio.to_thread(
                self._older_than_retention, consumer, topic, checkpoint.next_offset, end, info
            ):
                self.progress.topic(STREAM, topic, checkpoint.next_offset, end, False)
                return checkpoint.next_offset, checkpoint.generation, False
        generation = await self.store.begin_rebuild(use_case_id, topic, first, info.topic_id)
        logger.info(
            "Reading the state of use case %s from its first offset (generation %d)",
            use_case_id,
            generation,
        )
        self.progress.topic(STREAM, topic, first, end, True)
        return first, generation, True

    @staticmethod
    def _older_than_retention(
        consumer, topic: str, position: int, end: int, info: TopicInfo
    ) -> bool:
        """Whether unread messages are older than ``delete.retention.ms`` (deletes may be gone)."""
        from confluent_kafka import TopicPartition

        if position == end or info.delete_retention_ms is None:
            return False
        since = int(time.time() * 1000) - info.delete_retention_ms
        newer = consumer.offsets_for_times([TopicPartition(topic, 0, since)], timeout=10)[0].offset
        return newer < 0 or position < newer

    def _take(self, chunk: Chunk, topic: str, message) -> None:
        key = (message.key() or b"").decode("utf-8", errors="replace")
        ce_type = kafka.header(message, "ce_type")
        try:
            take(chunk, key, ce_type, message.value())
        except (ValueError, AttributeError, TypeError) as exception:
            logger.error(
                "Skipping %s @%s (%s, key %s): %s", topic, message.offset(), ce_type, key, exception
            )
