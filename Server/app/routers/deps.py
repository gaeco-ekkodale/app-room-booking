# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""FastAPI dependency helpers."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from ..config import settings
from ..database import get_db
from ..models.user import User, UserRole
from ..services.auth import (
    DEVELOPMENT_PRINCIPAL,
    AuthenticationError,
    AuthenticationUnavailable,
    Principal,
    decode_token,
    principal_from_claims,
)


def _bearer_token(request: Request) -> str | None:
    header = request.headers.get("Authorization")
    if not header:
        return None
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid Authorization header")
    return token


async def get_principal(request: Request) -> Principal:
    token = _bearer_token(request)
    if token is None:
        if settings.is_development:
            return DEVELOPMENT_PRINCIPAL
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Missing Authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        return principal_from_claims(await run_in_threadpool(decode_token, token))
    except AuthenticationUnavailable as exc:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Authentication service unavailable"
        ) from exc
    except AuthenticationError as exc:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Invalid token", headers={"WWW-Authenticate": "Bearer"}
        ) from exc


async def get_current_user(
    principal: Annotated[Principal, Depends(get_principal)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> User:
    """The booking user behind the token, created on first sight and updated from the token."""
    role = UserRole.admin if principal.is_admin else UserRole.user
    query = select(User).where(User.keycloak_subject == principal.subject)
    user = (await db.execute(query)).scalar_one_or_none()
    if user is None:
        db.add(
            User(
                keycloak_subject=principal.subject,
                email=principal.email,
                name=principal.name,
                role=role,
            )
        )
        try:
            await db.commit()
        except IntegrityError:
            # The client's first requests arrive together; another one created the user first.
            await db.rollback()
        user = (await db.execute(query)).scalar_one()
    elif (user.email, user.name, user.role) != (principal.email, principal.name, role):
        user.email, user.name, user.role = principal.email, principal.name, role
        await db.commit()
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "User is deactivated")
    return user


async def require_admin(
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    if current_user.role != UserRole.admin:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")
    return current_user


CurrentUser = Annotated[User, Depends(get_current_user)]
AdminUser = Annotated[User, Depends(require_admin)]
DB = Annotated[AsyncSession, Depends(get_db)]
