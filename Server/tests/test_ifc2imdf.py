# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""ifc2imdf end to end on a tiny IFC model built in the test: one storey, two spaces."""

import io
import json
import zipfile

import ifcopenshell
import ifcopenshell.api
import ifcopenshell.api.owner.settings
import pytest

from ifc2imdf.builder import convert


def _space(model, body, storey, name, x0):
    space = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcSpace", name=name)
    ifcopenshell.api.run("aggregate.assign_object", model, products=[space], relating_object=storey)
    ifcopenshell.api.run("geometry.edit_object_placement", model, product=space)
    representation = ifcopenshell.api.run(
        "geometry.add_profile_representation",
        model,
        context=body,
        profile=model.create_entity(
            "IfcRectangleProfileDef",
            ProfileType="AREA",
            XDim=4.0,
            YDim=5.0,
            Position=model.createIfcAxis2Placement2D(
                model.createIfcCartesianPoint((x0 + 2.0, 2.5))
            ),
        ),
        depth=3.0,
    )
    ifcopenshell.api.run(
        "geometry.assign_representation", model, product=space, representation=representation
    )
    return space


# IFC2X3: most Revit exports; it has no IfcFurniture, only IfcFurnishingElement.
@pytest.fixture(params=["IFC4", "IFC2X3"])
def ifc_path(tmp_path, request, monkeypatch):
    # Keep the file in a variable: an entity does not keep its file alive, and a collected file
    # leaves dangling pointers in ifcopenshell's C++ core (segfault).
    model = ifcopenshell.file(schema=request.param)
    if request.param == "IFC2X3":
        # IFC2X3 requires an owner history on every rooted entity.
        user = model.createIfcPersonAndOrganization(
            model.createIfcPerson(FamilyName="Test"), model.createIfcOrganization(Name="Test")
        )
        application = model.createIfcApplication(user.TheOrganization, "1", "Test", "Test")
        monkeypatch.setattr(ifcopenshell.api.owner.settings, "get_user", lambda _f: user)
        monkeypatch.setattr(
            ifcopenshell.api.owner.settings, "get_application", lambda _f: application
        )
    project = ifcopenshell.api.run(
        "root.create_entity", model, ifc_class="IfcProject", name="Test project"
    )
    ifcopenshell.api.run("unit.assign_unit", model)
    model3d = ifcopenshell.api.run("context.add_context", model, context_type="Model")
    body = ifcopenshell.api.run(
        "context.add_context",
        model,
        context_type="Model",
        context_identifier="Body",
        target_view="MODEL_VIEW",
        parent=model3d,
    )
    site = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcSite", name="Site")
    building = ifcopenshell.api.run(
        "root.create_entity", model, ifc_class="IfcBuilding", name="Test building"
    )
    storey = ifcopenshell.api.run(
        "root.create_entity", model, ifc_class="IfcBuildingStorey", name="Ebene 0"
    )
    for child, parent in ((site, project), (building, site), (storey, building)):
        ifcopenshell.api.run(
            "aggregate.assign_object", model, products=[child], relating_object=parent
        )
    for product in (site, building, storey):
        ifcopenshell.api.run("geometry.edit_object_placement", model, product=product)

    _space(model, body, storey, "1.01", 0.0).LongName = "Besprechung"
    _space(model, body, storey, "1.02", 4.0)

    path = tmp_path / "tiny.ifc"
    model.write(str(path))
    return path


def test_converts_storey_and_spaces_to_imdf(ifc_path):
    zip_bytes, building_name = convert(ifc_path, override_lat=52.52, override_lon=13.405)

    assert building_name == "Test building"
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as archive:
        names = set(archive.namelist())
        assert {"manifest.json", "level.geojson", "unit.geojson"} <= names
        levels = json.loads(archive.read("level.geojson"))["features"]
        units = json.loads(archive.read("unit.geojson"))["features"]

    assert len(levels) == 1
    assert len(units) == 2
    # Room name (LongName) as the unit's name, the number (Name) as alt_name - when both exist.
    labels = {
        (u["properties"]["name"]["und"], (u["properties"].get("alt_name") or {}).get("und"))
        for u in units
    }
    assert labels == {("1.02", None), ("Besprechung", "1.01")}
    for unit in units:
        lon, lat = unit["geometry"]["coordinates"][0][0]
        # Placed around the override origin, a few metres off at most.
        assert abs(lat - 52.52) < 0.001
        assert abs(lon - 13.405) < 0.001


def box(x0, y0, size):
    return [[x0, y0], [x0 + size, y0], [x0 + size, y0 + size], [x0, y0 + size], [x0, y0]]


def unit(unit_id, level, ring):
    from ifc2imdf.models import IMDFFeature, Polygon

    return IMDFFeature(
        id=unit_id, geometry=Polygon(coordinates=[ring]), properties={"level_id": level}
    )


def two_storeys():
    from types import SimpleNamespace

    return SimpleNamespace(
        storeys=[SimpleNamespace(id="L0", elevation=0.0), SimpleNamespace(id="L1", elevation=3.3)]
    )


def test_stairs_connect_the_room_below_with_the_room_above():
    from ifc2imdf.builder import _build_stair_relationships
    from ifc2imdf.geometry import ElementGeometry, LevelGeometry

    extract = two_storeys()
    levels = {
        "L0": LevelGeometry(
            "L0", [], [], None, stairs=[ElementGeometry("stair", box(0.0001, 0.0001, 0.00002))]
        ),
        "L1": LevelGeometry("L1", [], [], None),
    }
    units = [
        unit("hall", "L0", box(0, 0, 0.001)),
        unit("office", "L0", box(0.002, 0, 0.001)),
        unit("upstairs", "L1", box(0, 0, 0.001)),
    ]

    relationships = _build_stair_relationships(extract, levels, units)

    assert len(relationships) == 1
    props = relationships[0].properties
    assert (props["origin"]["id"], props["destination"]["id"]) == ("hall", "upstairs")
    assert props["through"] == {"id": "stair", "feature_type": "fixture"}


def test_a_stair_connects_where_it_starts_with_where_it_arrives():
    from ifc2imdf.builder import _build_stair_relationships
    from ifc2imdf.geometry import ElementGeometry, LevelGeometry

    # A straight flight from the hall up to the corridor; its middle lies in no room.
    stair = ElementGeometry(
        "stair", box(0, 0, 0.003), start_wgs84=[0.0005, 0.0005], end_wgs84=[0.0025, 0.0005]
    )
    levels = {
        "L0": LevelGeometry("L0", [], [], None, stairs=[stair]),
        "L1": LevelGeometry("L1", [], [], None),
    }
    units = [
        unit("hall", "L0", box(0, 0, 0.001)),
        unit("office above the hall", "L1", box(0, 0, 0.001)),
        unit("corridor", "L1", box(0.002, 0, 0.001)),
    ]

    relationships = _build_stair_relationships(two_storeys(), levels, units)

    props = relationships[0].properties
    assert (props["origin"]["id"], props["destination"]["id"]) == ("hall", "corridor")
