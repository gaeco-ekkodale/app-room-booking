# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Keycloak authentication: validates the bearer token against the realm's JWKS.

Signature, lifetime, issuer and audience are checked: the PluginHost exchanges the user's token
for one of this app's client (``app-room-booking``, ``KEYCLOAK_CLIENT_ID``) for every plugin of the
app - both menu entries and the viewer - so the token names it in ``aud``. The app's roles are the
client roles in ``resource_access.<client id>.roles``: ``admin`` administers rooms, desks and all
bookings; the group ``Admin`` has every role of the client.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache

import jwt
from jwt import PyJWKClient
from jwt.exceptions import InvalidTokenError, PyJWKClientConnectionError, PyJWKClientError

from ..config import settings

logger = logging.getLogger(__name__)


class AuthenticationError(Exception):
    """The token is missing, malformed or invalid."""


class AuthenticationUnavailable(Exception):
    """Keycloak's signing keys could not be fetched."""


#: The client role that administers RoomBooking (label app.client.role.admin).
ADMIN_ROLE = "admin"


@dataclass(frozen=True)
class Principal:
    """Who is calling, taken from the token."""

    subject: str
    email: str
    name: str
    is_admin: bool


#: The principal of every request in development mode, where no token is checked.
DEVELOPMENT_PRINCIPAL = Principal(
    subject="development", email="dev@localhost", name="Local developer", is_admin=True
)


@lru_cache(maxsize=1)
def _jwks_client() -> PyJWKClient:
    return PyJWKClient(settings.jwks_url, timeout=5)


def decode_token(token: str) -> dict:
    """Validates the token. Blocking (the JWKS is fetched over HTTP on a cache miss), so async
    callers run it in a thread."""
    try:
        signing_key = _jwks_client().get_signing_key_from_jwt(token).key
        return jwt.decode(
            token,
            signing_key,
            algorithms=["RS256"],
            issuer=settings.issuer,
            audience=settings.keycloak_client_id or None,
            options={
                "verify_aud": bool(settings.keycloak_client_id),
                "verify_iss": not settings.is_development,
            },
        )
    except PyJWKClientConnectionError as exc:
        logger.error("Could not fetch the Keycloak JWKS: %s", exc)
        raise AuthenticationUnavailable(str(exc)) from exc
    except PyJWKClientError as exc:
        # No key for the token's kid (rotated out, or not a Keycloak token): the token is bad,
        # Keycloak is fine.
        raise AuthenticationError(str(exc)) from exc
    except InvalidTokenError as exc:
        raise AuthenticationError(str(exc)) from exc


def principal_from_claims(claims: dict) -> Principal:
    """Reads subject, contact data and the admin flag from validated token claims."""
    subject = claims.get("sub")
    if not subject:
        raise AuthenticationError("token has no subject")

    client = claims.get("resource_access", {}).get(settings.keycloak_client_id) or {}
    roles = set(client.get("roles", []))

    email = claims.get("email") or claims.get("preferred_username") or subject
    name = claims.get("name") or claims.get("preferred_username") or email
    return Principal(
        subject=subject,
        email=email,
        name=name,
        is_admin=ADMIN_ROLE in roles,
    )
