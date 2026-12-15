# Architecture

## Parts

```
   PluginHost menu: Raumbuchung | Navigation        viewer bar: Buchung
              │              │                         │
   BookingApp │ NavigationApp│        SpaceBookingViewer
              ▼              ▼                         ▼
   room-booking-client  room-booking-navigation-client  room-booking-viewer   (one image)
              │ REST with a token of app-room-booking
              ▼
   room-booking-server (FastAPI)
     app.graph.usecases   ◄── ekkodale.gaeco.core-use-case.public.usecases
     app.graph.state      ◄── ekkodale.gaeco.graph.public.<useCaseId>.current (each assigned use case)
     app.graph.projector  ──► buildings / levels / rooms / desks
     app.graph.ifc_models ◄── ekkodale.gaeco.app-ifc-importer.public.files, file from S3, ifc2imdf
     app.graph.geometry   ──► shapes by IFC GlobalId, desks placed in rooms
     app.events.outbox    ──► ekkodale.gaeco.app-room-booking.public.spaces / .bookings
              │
              ▼
   room-booking-postgres (PostgreSQL 18)
```

| Folder | Content |
|---|---|
| `Server/app` | Python 3.15, FastAPI, SQLAlchemy (async), Alembic: the booking API, the Kafka readers, the projection, the outbox |
| `Server/ifc2imdf` | IFC to IMDF converter (IfcOpenShell, Shapely, pyproj), used by the service; see its [README](../../Server/ifc2imdf/README.md) |
| `Client/` | React 19, TypeScript, Vite, Tailwind CSS, MUI with MUI X DataGrid, MapLibre GL, TanStack Query; one Module Federation remote with the modules `BookingApp`, `NavigationApp` and `SpaceBookingViewer` |

All three frontends are plugins of the one app `app-room-booking` (label `app.client`) and share the
server. The viewer is registered for `IfcSpace` (and its predefined types) and `IfcFurniture*` of IFC
4.3. Both menu entries get both routes (`VITE_BOOKING_PATH`, `VITE_NAVIGATION_PATH`) so they can link
to each other.

MUI X needs `use-sync-external-store/shim`; `Client/vite.config.ts` aliases it to the stand-ins in
`Client/src/federation/`, which use React's own hook, so the remote shares one React with the host.

## Data flow

The service reads the use cases, the state topics of its assigned use cases and the IFC files from
Kafka ([Interfaces](02-interfaces.md)), derives the bookable buildings, storeys, rooms and desks into
its database ([Data model](03-data-model.md)) and publishes room and desk settings and bookings. It
writes nothing to the graph.

**Assigned use cases.** The service reads the state topics its own login sees in the broker's metadata
(`app.graph.assigned`). It asks when a reader starts and on `GET /use-cases/assigned`, which the menu
entries call when they open; never on a timer. A use case no longer assigned is hidden: its rows and
read position stay and it resumes when assigned again. Its rows go once the use case is deleted.

**Reading.** Per use case a reader (`GraphStateReader`) saves position, topic id and generation in
`state_checkpoints` with each chunk. A rebuild reads the topic again under a new generation and sweeps
older rows at its end; an empty topic never replaces data. Only nodes of the classes a building is made
of and relations under the tree's predicates are kept (`state_nodes`, `state_relations`).

**Merged graph.** `graph_nodes` and `graph_relations` hold the graph across use cases: a node exists
while one use case shows it active, with the values of all of them. An archived node counts as gone.
Only what changes there reaches `GraphProjector`, in the chunk's transaction.

**Projection.** `GraphProjector` re-derives each touched building: an IBPDI building with every IFC
tree linked to it (`BuildingHasIfcBuilding`), or an IfcBuilding no IBPDI building links to; storeys by
`aggregates` from the IfcBuilding, spaces by `aggregates` from a storey, furniture by `containsElement`
from a storey or space. Rows are matched by `graph_node_id`, never recreated; nodes that leave the graph
make their rows inactive, so past bookings still resolve. Storeys are ordered by the number in their
name (`Ebene -1`, `OG 2`, `UG`, `EG`).

**Floor plans.** `IfcModelService` downloads a new file, converts it with `ifc2imdf` and stores the
IMDF on the building (`buildings.imdf_data`). `link_geometry` puts the shapes on storeys, rooms and
desks by IFC GlobalId and places desks without a room in the room whose outline holds them. The
building's IBPDI address gives the coordinates, ahead of the model's own georeferencing. A file whose
building is not projected yet waits (`ifc_models.status = waiting`); a model that fails to convert does
not replace a working plan (`buildings.geometry_status`, `geometry_error`).

Nothing runs on a timer while all is done; only failures are retried after a pause.
