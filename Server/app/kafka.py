# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""How this service logs in to Kafka, and what every reader of it shares.

The broker accepts only SASL/OAUTHBEARER with a token of the client's service account (scope
``kafka``); librdkafka fetches and renews it, and keeps trying while the client does not exist
yet. Consumer groups and transactional ids start with the client id (``app-room-booking.``), which
is what the ACLs allow.
"""

from __future__ import annotations

from urllib.parse import unquote

from .config import Settings, settings

#: Errors of a topic that does not exist (yet), or no longer.
GONE_CODES = (
    "UNKNOWN_TOPIC_OR_PART",
    "UNKNOWN_TOPIC_ID",
    "_UNKNOWN_PARTITION",
    "_UNKNOWN_TOPIC",
)


def gone_errors() -> tuple:
    """The KafkaError codes of :data:`GONE_CODES` (imported late: the C extension is optional)."""
    from confluent_kafka import KafkaError

    return tuple(getattr(KafkaError, name) for name in GONE_CODES)


def check(config: Settings = settings) -> None:
    """Fails the start when Kafka is configured without the client or the token endpoint."""
    missing = [
        name
        for name, value in (
            ("KEYCLOAK_CLIENT_ID", config.keycloak_client_id),
            ("KEYCLOAK_CLIENT_SECRET", config.keycloak_client_secret),
            ("KAFKA_TOKEN_ENDPOINT", config.kafka_token_endpoint),
        )
        if not value.strip()
    ]
    if missing:
        raise RuntimeError(f"{', '.join(missing)} not set: the service cannot log in to Kafka.")


def login(config: Settings = settings) -> dict:
    """The librdkafka settings every client of this service starts from."""
    return {
        "bootstrap.servers": config.kafka_address,
        "security.protocol": config.kafka_security_protocol,
        "sasl.mechanism": "OAUTHBEARER",
        "sasl.oauthbearer.method": "oidc",
        "sasl.oauthbearer.client.id": config.keycloak_client_id,
        "sasl.oauthbearer.client.secret": config.keycloak_client_secret,
        "sasl.oauthbearer.token.endpoint.url": config.kafka_token_endpoint,
        "sasl.oauthbearer.scope": "kafka",
        # On Linux librdkafka retries a broker whose name does not resolve after this time,
        # without growing it; the default of 100 ms writes a line every 50 to 150 ms.
        "reconnect.backoff.ms": 1000,
    }


def group(purpose: str, config: Settings = settings) -> str:
    """A consumer group or transactional id the ACLs allow: ``app-<name>.<purpose>``."""
    return f"{config.keycloak_client_id}.{purpose}"


def reader_config(purpose: str, config: Settings = settings) -> dict:
    """The settings of a reader that assigns partition 0 itself.

    ``read_committed``, because every topic read here is written in transactions; the end of
    the committed data is reported (``enable.partition.eof``), which is where a reader has caught
    up. No position is taken from the broker. A fetch waits up to 5 s for data, so an idle reader
    asks the broker rarely; data still arrives at once.
    """
    name = group(purpose, config)
    return {
        **login(config),
        "group.id": name,
        "client.id": name,
        "isolation.level": "read_committed",
        "auto.offset.reset": "error",
        "enable.partition.eof": True,
        "enable.auto.commit": False,
        "enable.auto.offset.store": False,
        "fetch.queue.backoff.ms": 0,
        "fetch.wait.max.ms": 5000,
        # Bounded buffers: a reader never holds more than a few MB of a topic.
        "fetch.max.bytes": 16 * 1024 * 1024,
        "max.partition.fetch.bytes": 4 * 1024 * 1024,
        "queued.max.messages.kbytes": 16 * 1024,
    }


def key_parts(key: str) -> list[str]:
    """The parts of a key with several parts: split at ``/``, then percent-decode each."""
    return [unquote(part) for part in key.split("/")]


def header(message, name: str) -> str:
    """One header of a message as text; empty when it is missing."""
    for key, value in message.headers() or []:
        if key == name and value is not None:
            return (
                value.decode("utf-8", errors="replace") if isinstance(value, bytes) else str(value)
            )
    return ""
