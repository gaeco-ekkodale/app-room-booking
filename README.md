<div align="center">
  <img src="https://raw.githubusercontent.com/gaeco-ekkodale/.github/main/assets/gaeco_logo_horizontal_color.png" width="200" alt="gaeco logo">

  # app-room-booking

  <em>Books rooms and desks of the buildings in the gaeco graph and guides people to them on an indoor map.</em>

  [![License](https://img.shields.io/badge/license-fair--code-blue.svg)](LICENSE.md)
  [![Version](https://img.shields.io/github/v/release/gaeco-ekkodale/app-room-booking)](../../releases)

  [gaeco-ekkodale Organization](https://github.com/gaeco-ekkodale) · [All Repos](https://github.com/orgs/gaeco-ekkodale/repositories)
</div>

---

gaeco (Graphs for Architecture, Engineering, Construction, Operations) is an event-driven microservice platform for BIM data management. It translates external building-industry standards (IFC, IBPDI, Brick Schema, ASHRAE 223 and others) into a shared, versioned classification and relationship model (Guideline + Ontology) and exposes consistent, graph-based building data (Instance) across use cases and departments — without forcing every consumer onto one rigid schema. Built for organizations managing building/portfolio data across disconnected departmental systems (construction, facilities management, leasing, accounting) that need automatic, reliable data propagation instead of manual, error-prone hand-offs.

> This project is licensed under the [Source Available](LICENSE.md). Source code is viewable and usable; commercial use is restricted.

---

# app-room-booking

Books rooms and desks of the buildings in the gaeco graph and guides people to them on an indoor map.
One app, `app-room-booking`, with two menu entries and a viewer, all served by one Python service:

- **Raumbuchung**: book, change and cancel rooms and desks from lists; works for every building in the
  graph, with or without a floor plan. Admins release what may be booked.
- **Navigation**: an indoor map with storeys and routing between rooms, for buildings whose IFC model
  was uploaded with the IFC Importer.
- **Buchung**: a viewer in the viewer bar that books the room or desk selected in any app.

The service reads the use cases, the state topics of its assigned use cases and the IFC files from
Kafka, keeps bookings in its own PostgreSQL database and publishes
`ekkodale.gaeco.app-room-booking.public.spaces` and `.bookings`. It writes nothing to the graph.

## Running it

The app is part of the gaeco platform and is installed as a package by the AppOrchestrator
(`_docker/`). To start the platform, see the [quickstart](https://github.com/gaeco-ekkodale/gaeco).
RoomBooking shows buildings only after a use case is assigned to it and may read the building classes,
and books only what an admin released: [Setting up RoomBooking](docs/user/07-setup.md).

## Develop locally

With the gaeco platform running locally, from the repository root:

| Command | What it does |
|---|---|
| `start.bat 1 [channel]` | starts the app from images, no build; channel `1` latest-dev, `2` latest-test, `3` latest, `4` the tags in `_docker/.env` |
| `start.bat 2` | builds the images from local source, then starts the app |
| `start.bat 3` | builds the images, starts nothing |
| `start.bat nobuild` | mode 1 with the tags in `_docker/.env` |
| `start.bat demo` | runs the demo seed `_docker/demo/seed.py`: releases rooms of the Medical Clinic, adds desks and books some |

`start.bat demo` takes the stack's values from the `.env` of the gaeco repository and the helper
`gaeco_demo` from its `demodata/lib`: set `GAECO_EXT_DIR` to the gaeco repository (default `../gaeco`,
then `../gaeco-ext`).

`start.bat` creates a missing `_docker/.env` from `.env.example`. By hand:
`cd _docker && docker compose -f docker-compose.yml -f docker-compose.override.yml up -d`.

| Container | Local port |
|---|---|
| `room-booking-postgres` | 5493 |
| `room-booking-server` | 5595 (`/swagger`, `/health`) |
| `room-booking-client` (Raumbuchung) | 3137 |
| `room-booking-navigation-client` (Navigation) | 3138 |
| `room-booking-viewer` (Buchung) | 3139 |

Server and client alone (details in [development](docs/developer/05-development.md)):

```bash
cd Server && python -m pytest                                            # Python 3.15
cd Server && ENVIRONMENT=development uvicorn app.main:app --reload --port 8001
cd Client && cp .env.example .env && npm ci && npm run dev              # http://localhost:3000
cd Client && npm test && npm run lint && npm run build
```

The CI build (`build/`, `_pipeline/`) is not part of the public repository.

## Documentation

- [docs/user/](docs/user/README.md): booking, my bookings, navigation, administration, and
  [setting up RoomBooking](docs/user/07-setup.md) (use case, rights, release, checks, rebuilding)
- [docs/developer/](docs/developer/README.md): [architecture](docs/developer/01-architecture.md),
  [interfaces](docs/developer/02-interfaces.md), [data model](docs/developer/03-data-model.md),
  [configuration](docs/developer/04-configuration.md), [development](docs/developer/05-development.md)
  (local server, tests)
- [Server/ifc2imdf/README.md](Server/ifc2imdf/README.md): the IFC to IMDF converter
- Writing a gaeco app: [modules guide](https://github.com/gaeco-ekkodale/gaeco/tree/main/docs/developer/modules),
  [app template](https://github.com/gaeco-ekkodale/app-boilerplate)

## License

[Source Available](LICENSE.md): the source code is viewable and usable; commercial use is restricted.
