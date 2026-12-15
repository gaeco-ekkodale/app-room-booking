# Setting up RoomBooking in a gaeco environment

RoomBooking is installed as a package by the AppOrchestrator. Installing the platform is covered by the
[quickstart](https://github.com/gaeco-ekkodale/gaeco); use cases and rights in general by the
[user guide](https://github.com/gaeco-ekkodale/gaeco/tree/main/docs/user).

## Requirements

- The gaeco platform: Kafka with the event router, the PlatformConfig Server and the PluginHost. The
  platform creates the Keycloak client `app-room-booking`, its role `admin` and its Kafka rights from
  the labels; the group `Admin` gets the role.
- Buildings in the graph as IBPDI buildings linked to IFC trees
  (`IfcBuilding → IfcBuildingStorey → IfcSpace`, furniture by `containsElement`), from an IFC upload or
  created by hand.
- For floor plans and routing: the IFC Importer with its file topic and read access to the platform's
  S3 store (`S3_*`). Without it booking works and Navigation stays empty.

## Steps

1. Install the package; the AppOrchestrator asks for the variables in `_docker/.env.schema.yaml`
   ([configuration](../developer/04-configuration.md)). The database password and the client secret are
   generated.
2. Assign a use case to RoomBooking in Platform Config. RoomBooking reads only the state topics of
   assigned use cases; without one, Raumbuchung and Navigation say so.
3. Give the use case the read rights below.
4. Start the package. The service migrates its database and reads the use cases, the state topics and
   the IFC file topic from their beginning; the menu entries show the progress.
5. Buildings with storeys and spaces appear in Raumbuchung within seconds; buildings with a published
   IFC model get a floor plan a little later and appear in Navigation.
6. **Before go-live an admin releases what may be booked** (tab Verwaltung). Every room and desk
   starts locked.

## Rights in the use case

The event router puts on a use case's state topic only what the use case may read. **Without these
rights the buildings stay out of RoomBooking and nothing reports an error.** RoomBooking writes no
graph data and needs no Write right. One of the use case's user groups needs **Read** on:

| Guideline | Class | Why | Properties read |
| --- | --- | --- | --- |
| IBPDI | `Building` | the bookable building | `Building/Name`, `Name` |
| IBPDI | `Address` | address and coordinates | `StreetName`, `HouseNumber`, `PostalCode`, `City`, `DeprecatedLatitude`, `DeprecatedLongitude` (or `Latitude`, `Longitude`) |
| IFC 4.3 | `IfcProject`, `IfcSite` | the path from the IBPDI building to the IfcBuilding of an uploaded model | - |
| IFC 4.3 | `IfcBuilding` | the IFC tree of a building | `Name` |
| IFC 4.3 | `IfcBuildingStorey` | storeys | `Name`, `LongName`, `GlobalId` |
| IFC 4.3 | `IfcSpace` and its predefined types | rooms | `Name`, `LongName`, `GlobalId`, `NetFloorArea` |
| IFC 4.3 | `IfcFurniture` and its predefined types | desks | `Name`, `ObjectType`, `GlobalId` |

A class rule covers all properties. Relations follow the nodes and need no rule:
`BuildingHasIfcBuilding`, `aggregates`, `containsElement`, `addressHasBuilding`.

Set them in the Access Service UI, or with `tools/rights-roombooking.py`, which does the same through
the Access Service API and never lowers an existing right:

```bash
python -I tools/rights-roombooking.py            # set the rights, then check
python -I tools/rights-roombooking.py check      # only report what the use case may read
```

It logs in as a user of the group Admin through the PluginHost. Settings from the environment:
`GAECO_USE_CASE` (name or id, default `Demo`), `GAECO_GROUP` (`Admin`), `GAECO_RIGHT` (`Read`, or
`Write` for a use case whose buildings are created by hand in it), `GAECO_KEYCLOAK`, `GAECO_PLUGINHOST`,
`GAECO_ACCESS` (default the local ports 9345, 5240, 5131), `GAECO_USER`, `GAECO_PASSWORD` (default the
admin of the local realm). Without Python on the host:

```bash
docker run --rm -v "<repo>/tools:/tools:ro" -e GAECO_KEYCLOAK=http://host.docker.internal:9345 \
  -e GAECO_PLUGINHOST=http://host.docker.internal:5240 -e GAECO_ACCESS=http://host.docker.internal:5131 \
  python:3.15-slim python -I /tools/rights-roombooking.py
```

## Desks and admins

Furniture is a bookable desk by default when its ObjectType or Name matches `DESK_PATTERN`
("Tisch 1200x800" yes, "Tischkicker" and "Bistrotisch" no); admins override it per piece. A desk
belongs to the room that contains it in the graph, otherwise to the room whose floor-plan outline
contains it, otherwise only to its storey.

A user is an admin with the client role `admin` of `app-room-booking` (label
`app.client.role.admin`). The PluginHost gives every role of the client to the group `Admin`; other
users get it in Keycloak.

## Checking it

- `GET https://roombooking.api.<DOMAIN>/health` returns 200; Swagger UI at `/swagger`.
- `GET /buildings/` (bearer token) lists the buildings with `has_geometry` and `geometry_status`
  (`ready`, `waiting`, `failed` with `geometry_error`).
- The log says how many desks were placed by the floor plan and how many spaces a conversion found.

## Rebuilding the projection

Buildings, storeys, rooms and desks are derived from the graph; **bookings, users and the admin
settings are not**. To rebuild the projection without losing them, stop the service and run against
its database:

```sql
DELETE FROM state_checkpoints;
DELETE FROM state_relations;
DELETE FROM state_nodes;
DELETE FROM graph_relations;
DELETE FROM graph_nodes;
```

On the next start it reads the state topics again and matches every row by its graph node id, so rooms,
desks and their bookings are kept. Do not delete the `roombooking/postgres` volume unless the bookings
may go too.
