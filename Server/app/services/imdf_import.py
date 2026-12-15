# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Parse an IMDF ZIP archive and persist Building / Level / Room records."""
from __future__ import annotations

import io
import json
import zipfile
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from ..models.building import Building
from ..models.level import Level
from ..models.room import Room
from .space_rules import apply_rules

# Categories typically found in open-plan offices
_OPEN_PLAN_CATEGORIES = {"office"}

#: Bounds of an uploaded archive: the file, and what its GeoJSON unpacks to. A floor plan of a
#: large building is a few MB; the bounds stop a zip bomb, not a real model.
MAX_UPLOAD_BYTES = 50 * 1024 * 1024
MAX_UNPACKED_BYTES = 500 * 1024 * 1024


class InvalidImdf(ValueError):
    """The archive is no IMDF this service can read, or unpacks to too much."""


def _lang(value: dict[str, str] | str | None, lang: str = "de") -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return value.get(lang) or value.get("en") or next(iter(value.values()), None)


def _parse_imdf_zip(zip_bytes: bytes, max_unpacked: int | None = None) -> dict[str, Any]:
    """Extract and parse all GeoJSON files from an IMDF ZIP. With ``max_unpacked`` (an upload),
    an archive that declares more is refused before anything is unpacked; a member is never
    unpacked beyond its declared size."""
    try:
        with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
            members = [
                info
                for info in zf.infolist()
                if info.filename.endswith(".geojson") or info.filename == "manifest.json"
            ]
            if max_unpacked is None or sum(m.file_size for m in members) <= max_unpacked:
                return {
                    m.filename.removesuffix(".geojson"): json.loads(zf.read(m)) for m in members
                }
    except (zipfile.BadZipFile, ValueError) as error:  # JSON and UTF-8 errors are ValueErrors
        raise InvalidImdf(f"No readable IMDF archive: {error}") from error
    raise InvalidImdf(f"The archive unpacks to more than {max_unpacked >> 20} MB.")


async def import_imdf(
    db: AsyncSession,
    zip_bytes: bytes,
    building_name: str,
    address: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
) -> Building:
    """
    Import an IMDF ZIP into the database.

    Creates one Building, N Level rows, and M Room rows.
    Returns the created Building.
    """
    imdf = _parse_imdf_zip(zip_bytes, max_unpacked=MAX_UNPACKED_BYTES)

    # --- Building ---
    # The user-provided building_name always takes precedence.  Fall back to
    # the IMDF venue name only when no explicit name was given (empty string).
    venue_features = imdf.get("venue", {}).get("features", [])
    resolved_name = building_name.strip() if building_name else ""
    if not resolved_name and venue_features:
        resolved_name = _lang(venue_features[0].get("properties", {}).get("name")) or "Building"

    building = Building(
        name=resolved_name or "Building", address=address, lat=lat, lon=lon, imdf_data=imdf
    )
    db.add(building)
    await db.flush()  # get building.id

    # --- Levels ---
    level_features = imdf.get("level", {}).get("features", [])
    level_map: dict[str, Level] = {}  # imdf_id → Level ORM object

    for feat in level_features:
        props = feat.get("properties", {})
        imdf_id: str = feat.get("id") or feat.get("properties", {}).get("id", "")
        name = _lang(props.get("name")) or imdf_id
        short_name = _lang(props.get("short_name"))
        ordinal = props.get("ordinal", 0)
        elevation = props.get("elevation")
        footprint = feat.get("geometry")

        level = Level(
            building_id=building.id,
            imdf_id=imdf_id,
            name=name,
            short_name=short_name,
            ordinal=ordinal,
            elevation=elevation,
            footprint=footprint,
        )
        db.add(level)
        level_map[imdf_id] = level

    await db.flush()  # get level IDs

    # --- Rooms (units) ---
    unit_features = imdf.get("unit", {}).get("features", [])

    for feat in unit_features:
        props = feat.get("properties", {})
        category: str = props.get("category", "unspecified")

        level_id_ref: str = props.get("level_id", "")
        level = level_map.get(level_id_ref)
        if level is None:
            continue  # skip units without a matching level

        name = _lang(props.get("name")) or props.get("correlation_id") or "Raum"
        is_open_plan = category in _OPEN_PLAN_CATEGORIES
        geometry = feat.get("geometry")

        room = Room(
            level_id=level.id,
            imdf_id=feat.get("id"),
            name=name,
            category=category,
            is_open_plan=is_open_plan,
            # Pinned, or apply_rules would derive it from the (missing) desks.
            open_plan_override=True if is_open_plan else None,
            geometry=geometry,
        )
        db.add(room)

    await db.flush()
    await apply_rules(db, building)
    await db.commit()
    await db.refresh(building)
    return building
