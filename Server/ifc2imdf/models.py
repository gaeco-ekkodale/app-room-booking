# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""IMDF GeoJSON feature models."""

from __future__ import annotations

import uuid
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


def new_id() -> str:
    return str(uuid.uuid4())


# ---------------------------------------------------------------------------
# Geometry primitives
# ---------------------------------------------------------------------------

class Point(BaseModel):
    type: str = "Point"
    coordinates: list[float]


class Polygon(BaseModel):
    type: str = "Polygon"
    coordinates: list[list[list[float]]]


class MultiPolygon(BaseModel):
    type: str = "MultiPolygon"
    coordinates: list[list[list[list[float]]]]


Geometry = Point | Polygon | MultiPolygon


# ---------------------------------------------------------------------------
# IMDF unit categories (subset relevant for room booking)
# ---------------------------------------------------------------------------

class UnitCategory(str, Enum):
    room = "room"
    office = "office"
    conferenceroom = "room.conferenceroom"
    corridor = "corridor"
    restroom = "restroom"
    stairs = "stairs"
    elevator = "elevator"
    storage = "storage"
    lobby = "lobby"
    unspecified = "unspecified"


# ---------------------------------------------------------------------------
# IMDF feature base
# ---------------------------------------------------------------------------

class IMDFFeature(BaseModel):
    type: str = "Feature"
    id: str = Field(default_factory=new_id)
    geometry: Any
    properties: dict[str, Any]


class IMDFFeatureCollection(BaseModel):
    type: str = "FeatureCollection"
    features: list[IMDFFeature] = Field(default_factory=list)

    def model_dump_geojson(self) -> dict:
        # geometry must be present (null is valid GeoJSON); only exclude other None fields
        data = self.model_dump(mode="json")
        data["features"] = [
            {k: v for k, v in f.items() if k == "geometry" or v is not None}
            for f in data["features"]
        ]
        return data


# ---------------------------------------------------------------------------
# Typed feature builders
# ---------------------------------------------------------------------------

class AddressProperties(BaseModel):
    address: str | None = None
    unit: str | None = None
    locality: str | None = None
    province: str | None = None
    country: str | None = None
    postal_code: str | None = None
    postal_code_suffix: str | None = None
    phone: str | None = None
    category: str = "address"


class VenueProperties(BaseModel):
    name: dict[str, str] | None = None
    alt_name: dict[str, str] | None = None
    category: str = "venue"
    restriction: str | None = None
    hours: str | None = None
    phone: str | None = None
    website: str | None = None
    address_id: str | None = None


class BuildingProperties(BaseModel):
    name: dict[str, str] | None = None
    alt_name: dict[str, str] | None = None
    category: str = "parking"
    restriction: str | None = None
    address_id: str | None = None


class LevelProperties(BaseModel):
    name: dict[str, str]
    short_name: dict[str, str] | None = None
    category: str = "unspecified"
    restriction: str | None = None
    outdoor: bool = False
    ordinal: int = 0
    address_id: str | None = None
    building_ids: list[str] = Field(default_factory=list)
    display_point: Point | None = None


class UnitProperties(BaseModel):
    name: dict[str, str] | None = None
    alt_name: dict[str, str] | None = None
    category: UnitCategory = UnitCategory.unspecified
    restriction: str | None = None
    level_id: str = ""
    address_id: str | None = None
    correlation_id: str | None = None
    accessibility: dict | None = None
    display_point: Point | None = None


class OpeningProperties(BaseModel):
    name: dict[str, str] | None = None
    alt_name: dict[str, str] | None = None
    category: str = "openarea"
    accessibility: dict | None = None
    access_control: dict | None = None
    door: dict | None = None
    level_id: str = ""
    address_id: str | None = None
    correlation_id: str | None = None
    display_point: Point | None = None


class RelationshipProperties(BaseModel):
    """IMDF relationship connecting vertical-circulation units across levels."""
    category: str = "traversable"
    direction: str = "undirected"
    origin: dict[str, str] = Field(default_factory=dict)
    intermediary: list[dict[str, str]] = Field(default_factory=list)
    destination: dict[str, str] = Field(default_factory=dict)
    through: dict[str, str] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Full IMDF dataset container
# ---------------------------------------------------------------------------

class IMDFDataset(BaseModel):
    address: IMDFFeatureCollection = Field(default_factory=IMDFFeatureCollection)
    venue: IMDFFeatureCollection = Field(default_factory=IMDFFeatureCollection)
    building: IMDFFeatureCollection = Field(default_factory=IMDFFeatureCollection)
    level: IMDFFeatureCollection = Field(default_factory=IMDFFeatureCollection)
    unit: IMDFFeatureCollection = Field(default_factory=IMDFFeatureCollection)
    opening: IMDFFeatureCollection = Field(default_factory=IMDFFeatureCollection)
    relationship: IMDFFeatureCollection = Field(default_factory=IMDFFeatureCollection)
    fixture: IMDFFeatureCollection = Field(default_factory=IMDFFeatureCollection)
