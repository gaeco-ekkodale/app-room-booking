# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""POST /buildings/import: an IMDF archive is read within bounds, anything else is a 4xx."""

import io
import json
import zipfile

from app.routers import buildings
from app.services import imdf_import

LEVEL = {
    "type": "Feature",
    "id": "L0",
    "properties": {"name": {"de": "Erdgeschoss"}, "ordinal": 0},
    "geometry": None,
}
UNIT = {
    "type": "Feature",
    "id": "U1",
    "properties": {"name": {"de": "Büro 1"}, "category": "room", "level_id": "L0"},
    "geometry": None,
}


def _archive(**files: object) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in files.items():
            archive.writestr(f"{name}.geojson", json.dumps(content))
    return buffer.getvalue()


def _features(*features: dict) -> dict:
    return {"type": "FeatureCollection", "features": list(features)}


async def _upload(client, content: bytes, filename: str = "musterhaus.zip"):
    return await client.post(
        "/buildings/import",
        files={"file": (filename, content, "application/zip")},
        data={"name": "Musterhaus"},
    )


async def test_an_imdf_archive_becomes_a_building_with_its_rooms(client):
    response = await _upload(client, _archive(level=_features(LEVEL), unit=_features(UNIT)))

    assert response.status_code == 201
    levels = (await client.get(f"/buildings/{response.json()['id']}/levels")).json()
    rooms = (await client.get("/rooms/", params={"level_id": levels[0]["id"]})).json()
    assert [r["name"] for r in rooms] == ["Büro 1"]


async def test_a_file_that_is_no_zip_is_a_bad_request(client):
    response = await _upload(client, b"not a zip archive")

    assert response.status_code == 400


async def test_an_archive_that_unpacks_to_too_much_is_refused_unread(client, monkeypatch):
    monkeypatch.setattr(imdf_import, "MAX_UNPACKED_BYTES", 1024)
    padding = {"type": "FeatureCollection", "features": [], "pad": " " * 4096}

    response = await _upload(client, _archive(level=_features(LEVEL), unit=padding))

    assert response.status_code == 400
    assert "unpacks to more than" in response.json()["detail"]


async def test_an_upload_over_the_size_limit_is_refused(client, monkeypatch):
    monkeypatch.setattr(buildings, "MAX_UPLOAD_BYTES", 16)

    response = await _upload(client, _archive(level=_features(LEVEL)))

    assert response.status_code == 413
