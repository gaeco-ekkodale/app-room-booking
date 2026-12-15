# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Keycloak principals, user provisioning and the development bypass."""

import pytest
from jwt.exceptions import PyJWKClientConnectionError, PyJWKClientError
from sqlalchemy.engine import make_url

from app import config
from app.config import settings
from app.models.user import UserRole
from app.routers import deps
from app.services import auth
from app.services.auth import (
    AuthenticationError,
    AuthenticationUnavailable,
    decode_token,
    principal_from_claims,
)


@pytest.fixture
def production(monkeypatch):
    monkeypatch.setattr(settings, "environment", "production")


@pytest.fixture(autouse=True)
def client_id(monkeypatch):
    monkeypatch.setattr(settings, "keycloak_client_id", "app-room-booking")


def test_admin_from_the_client_role_admin():
    claims = {"sub": "s1", "resource_access": {"app-room-booking": {"roles": ["user", "admin"]}}}

    assert principal_from_claims(claims).is_admin


@pytest.mark.parametrize(
    "claims",
    [
        {"realm_access": {"roles": ["admin"]}},
        {"groups": ["/Admin"]},
        {"resource_access": {"app-room-booking": {"roles": ["user"]}}},
        {"resource_access": {"core-homepage": {"roles": ["admin"]}}},
    ],
)
def test_only_the_client_role_admin_administers(claims):
    assert not principal_from_claims({"sub": "s1", **claims}).is_admin


def test_the_audience_is_the_app_client(monkeypatch):
    seen = {}

    class Client:
        def get_signing_key_from_jwt(self, _token):
            return type("Key", (), {"key": "k"})()

    def decode(_token, _key, **kwargs):
        seen.update(kwargs)
        return {}

    monkeypatch.setattr(auth, "_jwks_client", Client)
    monkeypatch.setattr(auth.jwt, "decode", decode)

    decode_token("t")

    assert seen["audience"] == "app-room-booking"
    assert seen["options"]["verify_aud"] is True


def test_production_is_the_default(monkeypatch):
    monkeypatch.delenv("ENVIRONMENT", raising=False)

    assert not config.Settings(_env_file=None).is_development


def test_database_password_is_escaped():
    url = config.Settings(_env_file=None, db_password="p@ss/50%off").sqlalchemy_url

    assert make_url(url).password == "p@ss/50%off"


@pytest.mark.parametrize(
    ("error", "raised"),
    [
        (PyJWKClientConnectionError("down"), AuthenticationUnavailable),
        (PyJWKClientError("no key for kid"), AuthenticationError),
    ],
)
def test_unknown_key_is_a_bad_token_and_only_a_fetch_failure_is_unavailable(
    monkeypatch, error, raised
):
    class Client:
        def get_signing_key_from_jwt(self, _token):
            raise error

    monkeypatch.setattr(auth, "_jwks_client", Client)

    with pytest.raises(raised):
        decode_token("t")


def test_plain_user_is_no_admin():
    principal = principal_from_claims(
        {"sub": "s1", "preferred_username": "anna", "realm_access": {"roles": ["offline_access"]}}
    )

    assert not principal.is_admin
    assert principal.email == "anna"
    assert principal.name == "anna"


def test_token_without_subject_is_rejected():
    with pytest.raises(AuthenticationError):
        principal_from_claims({"email": "a@x.de"})


async def test_development_signs_in_as_local_admin(client):
    response = await client.get("/me")

    assert response.status_code == 200
    assert response.json()["role"] == UserRole.admin.value


@pytest.mark.usefixtures("production")
async def test_missing_token_is_401_outside_development(client):
    response = await client.get("/me")

    assert response.status_code == 401


@pytest.mark.usefixtures("production")
async def test_first_request_creates_the_user_and_later_ones_update_it(client, monkeypatch):
    claims = {"sub": "kc-1", "email": "old@x.de", "name": "Anna"}
    monkeypatch.setattr(deps, "decode_token", lambda _token: claims)
    headers = {"Authorization": "Bearer t"}

    first = (await client.get("/me", headers=headers)).json()
    claims.update(email="new@x.de", resource_access={"app-room-booking": {"roles": ["admin"]}})
    second = (await client.get("/me", headers=headers)).json()

    assert first["id"] == second["id"]
    assert first["role"] == UserRole.user.value
    assert second["email"] == "new@x.de"
    assert second["role"] == UserRole.admin.value
