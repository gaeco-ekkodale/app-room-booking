# ifc2imdf – IFC to IMDF Converter

Converts BIM models in IFC format to Apple's Indoor Mapping Data Format (IMDF). The RoomBooking
service uses it to turn the IFC files of the IFC Importer into floor plans for the navigation. The
output is a `.imdf.zip` archive that any GeoJSON-capable indoor map renderer can show.

## Table of Contents

- [Overview](#overview)
- [IFC Support & Findings](#ifc-support--findings)
- [Entity Mapping](#entity-mapping)
- [Category Mapping](#category-mapping)
- [Limitations & Known Issues](#limitations--known-issues)
- [Installation](#installation)
- [Usage – CLI](#usage--cli)
- [IMDF Output Structure](#imdf-output-structure)

---

## Overview

```
IFC file (.ifc / .ifczip)
        │
        ▼  IfcOpenShell (parse + triangulate geometry)
        │
        ▼  Shapely (floor triangles of the 3D mesh → 2D footprint polygon)
        │
        ▼  pyproj (local metres → WGS84 via AEQD projection)
        │
        ▼
IMDF ZIP archive
  ├── manifest.json
  ├── address.geojson
  ├── venue.geojson
  ├── building.geojson
  ├── level.geojson   ← one feature per IfcBuildingStorey
  ├── unit.geojson    ← one feature per IfcSpace (rooms, the booking unit)
  ├── opening.geojson ← one feature per IfcDoor
  ├── relationship.geojson ← doors between rooms, stairs and stairwells between storeys
  └── fixture.geojson ← one feature per furnishing element (desks)
```

---

## IFC Support & Findings

### Schema versions

| Schema | Status | Notes |
| --- | --- | --- |
| IFC2X3 | Supported | Most Revit exports; tested against two real projects |
| IFC4 | Supported | Uses `IfcMapConversion` for georeferencing when present |
| IFC4x3 | Untested | Should work; same entity names as IFC4 |

### Georeferencing

The converter applies a two-step lookup to establish the WGS84 origin:

1. **`IfcMapConversion`** (IFC4+) — direct eastings/northings, used when present.  
2. **`IfcSite.RefLatitude` / `RefLongitude`** (IFC2X3) — compound degree-minute-second tuples, converted to decimal degrees.

**If neither is present** (common in Revit exports that were never geolocated), coordinates in the output are in local project metres centred on the IFC origin. The map will not align to a real-world position. Fix by passing `--lat`/`--lon` on the CLI; the service passes the coordinates of the building's
IBPDI address, which win over the model's own georeferencing.

True north rotation is extracted from `IfcGeometricRepresentationContext.TrueNorth` and applied before WGS84 projection.

### German/Austrian BIM model conventions

German-language BIM models (Revit, Allplan, ArchiCAD) typically create many structural reference storeys alongside architectural floors:

| Storey name pattern | Meaning | Has spaces |
| --- | --- | --- |
| `OK FFB …` / `OK RFB …` | Oberkante Fertig-/Rohfußboden (finished/raw floor top) | **Yes** – main architectural level |
| `UK RFB …` / `UK Decke …` | Unterkante Rohfußboden / Decke (bottom of slab) | No |
| `UK Schacht` | Shaft bottom | No |
| `OK Dachaufbau` | Roof build-up top | No |

All storeys are included in `level.geojson` with correct ordinals. Empty levels have `geometry: null`. Consumers can filter by `unit count > 0` or by the `ordinal` field.

### Geometry extraction

- IfcOpenShell renders each `IfcSpace`, `IfcDoor`, furnishing element and stair using its full 3D geometry engine with world coordinates.
- The footprint is the union of the mesh triangles at floor level (within 30 cm of the lowest vertex), projected onto the XY plane; concave (L-, U-shaped) rooms keep their outline.
- Elements without floor triangles (some door representations) fall back to the convex hull of all projected vertices.
- The level `footprint` is the `unary_union` of all space polygons on that storey.

---

## Entity Mapping

| IFC entity | IMDF feature type | File |
| --- | --- | --- |
| `IfcBuilding` | `building` + `venue` | `building.geojson`, `venue.geojson` |
| `IfcBuildingStorey` | `level` | `level.geojson` |
| `IfcSpace` | `unit` | `unit.geojson` |
| `IfcDoor` | `opening`; a door shared by two rooms also a `relationship` | `opening.geojson`, `relationship.geojson` |
| `IfcFurnishingElement` (`IfcFurniture`) | `fixture`, id = IFC GlobalId | `fixture.geojson` |
| `IfcStair` (with its `IfcStairFlight` parts) | `relationship` between the room it starts in and the room above | `relationship.geojson` |
| `IfcSite` | Georeferencing origin | — |
| `IfcMapConversion` | Georeferencing origin (IFC4+) | — |
| `IfcGeometricRepresentationContext.TrueNorth` | North rotation | — |

### Level properties

| IMDF field | Source |
| --- | --- |
| `name.und` | `IfcBuildingStorey.Name` |
| `short_name.und` | Ordinal index (0 = lowest) |
| `ordinal` | Computed from ascending `Elevation` |
| `outdoor` | Always `false` (no IFC equivalent) |
| `building_ids` | Parent building GUID |
| `geometry` | `unary_union` of space footprints |

### Unit properties

| IMDF field | Source |
| --- | --- |
| `name.und` | `IfcSpace.LongName` → `IfcSpace.Name` → *(omitted)* |
| `category` | See [Category Mapping](#category-mapping) |
| `level_id` | Parent `IfcBuildingStorey.GlobalId` |
| `correlation_id` | `IfcSpace.GlobalId` (round-trip reference) |
| `geometry` | Floor-level triangles of the mesh, projected to XY |
| `display_point` | Centroid of geometry |

---

## Category Mapping

### By `PredefinedType`

Evaluated first if `IfcSpace.PredefinedType` is set.

| IFC PredefinedType | IMDF category |
| --- | --- |
| `OFFICE` | `office` |
| `MEETINGROOM` | `room.conferenceroom` |
| `CORRIDOR` | `corridor` |
| `TOILET` / `WC` | `restroom` |
| `STAIRS` / `STAIRCASE` | `stairs` |
| `ELEVATOR` / `LIFT` | `elevator` |
| `STORAGE` | `storage` |
| `LOBBY` | `lobby` |

### By name keyword (fallback)

Evaluated against `LongName` or `Name` (case-insensitive) when no `PredefinedType` matches.

| Keyword (DE/EN) | IMDF category |
| --- | --- |
| `büro`, `office` | `office` |
| `konferenz`, `besprechung`, `meeting` | `room.conferenceroom` |
| `flur`, `korridor`, `corridor` | `corridor` |
| `wc`, `toilet`, `bad` | `restroom` |
| `treppe`, `stairs` | `stairs` |
| `aufzug`, `lift`, `elevator` | `elevator` |
| `lager`, `keller`, `storage` | `storage` |
| `foyer`, `lobby`, `eingang` | `lobby` |
| *(no match)* | `room` |

To extend the mapping, edit `_NAME_KEYWORD_MAP` in [`builder.py`](builder.py).

---

## Limitations & Known Issues

| # | Issue | Workaround |
| --- | --- | --- |
| 1 | No georeferencing in IFC → local-metre coordinates | Pass `--lat`/`--lon` matching the building entrance |
| 2 | Many empty structural storeys in DE/AT BIM files | Filter `level.geojson` features by `unit count > 0` in your consumer |
| 3 | `IfcMapConversion` absent in IFC2X3 | Handled; falls back to `IfcSite` automatically |
| 4 | Building name is often just `"Building"` in Revit exports | Set `IfcBuilding.Name` in the authoring tool before export |
| 5 | Non-UTF-8 filenames with umlauts on Windows console | Data in the ZIP is always UTF-8; console display is a Windows code page issue |

---

## Installation

`ifc2imdf` is a package inside the RoomBooking service, not a service of its own: there is no REST
API and no separate image. It needs **Python 3.15** and installs with the service's dependencies:

```bash
cd Server
pip install -r requirements.txt
```

### Dependencies

| Package | Version | Purpose |
| --- | --- | --- |
| `ifcopenshell` | 0.9.x | IFC parsing and geometry triangulation |
| `shapely` | ≥ 2.0 | 2D polygon operations (union, convex hull, validation) |
| `pyproj` | ≥ 3.5 | Coordinate transformation: local metres → WGS84 |
| `pydantic` | ≥ 2.0 | IMDF data models and validation |

---

## Usage – CLI

Run from `Server/`:

```bash
# Basic conversion (coordinates in local metres if IFC has no georef)
python -m ifc2imdf.cli path/to/building.ifc

# With explicit georeferencing
python -m ifc2imdf.cli path/to/building.ifc --lat 47.3769 --lon 8.5417

# Custom output path + verbose logging
python -m ifc2imdf.cli path/to/building.ifc -o output/building.imdf.zip -v
```

```
usage: ifc2imdf [-h] [-o OUTPUT] [--lat LAT] [--lon LON] [-v] input

positional arguments:
  input                 Path to the .ifc or .ifczip file

options:
  -o, --output OUTPUT   Output path for the IMDF ZIP (default: <input>.imdf.zip)
  --lat LAT             Override building latitude (WGS84)
  --lon LON             Override building longitude (WGS84)
  -v, --verbose         Enable debug logging
```

---

## IMDF Output Structure

```
building.imdf.zip
├── manifest.json          version, creation date, language tag
├── address.geojson        building address (geometry: null)
├── venue.geojson          overall venue footprint (ground floor)
├── building.geojson       building footprint (ground floor)
├── level.geojson          one Feature per IfcBuildingStorey
├── unit.geojson           one Feature per IfcSpace — the booking units
├── opening.geojson        one Feature per IfcDoor
├── relationship.geojson   traversable connections: doors, stairs, stairwells
└── fixture.geojson        one Feature per furnishing element
```

All coordinate rings follow the GeoJSON right-hand rule (exterior rings counter-clockwise).  
Language tags use `"und"` (undetermined) since no locale is available from IFC.

### Inspecting the output

The IMDF ZIP is standard GeoJSON. You can inspect it with:

```bash
unzip -p building.imdf.zip unit.geojson | python -m json.tool | head -60
```

Or drag the extracted `.geojson` files into [geojson.io](https://geojson.io) for visual inspection.  
Note: without real georeferencing the coordinates will be near `[0, 0]` (Gulf of Guinea).
