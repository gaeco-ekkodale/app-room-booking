# Development

The local start is in the [README](../../README.md#develop-locally); setting the app up in an
environment in [Setting up RoomBooking](../user/07-setup.md).

## Server without Docker

Python 3.15 (or the dev container in `.devcontainer/`):

```bash
cd Server
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
docker run -d --name roombooking-db -p 5432:5432 -e POSTGRES_USER=roombooking \
  -e POSTGRES_PASSWORD=roombooking -e POSTGRES_DB=roombooking postgres:18-alpine
alembic upgrade head
ENVIRONMENT=development uvicorn app.main:app --reload --port 8001   # /swagger
```

A new migration after a model change: `alembic revision --autogenerate -m "<what>"`.

## Tests

- Server: `cd Server && python -m pytest` (SQLite in memory). Tests marked `integration` need Kafka and
  PostgreSQL, `slow` ones convert real IFC models. Lint: `ruff check .`.
- Client: `cd Client && npm test` (vitest), `npm run test:ci` with coverage, `npm run lint`.
- As the pipelines do: `./build.sh --target ServerCI`, `./build.sh --target ClientCI` (Windows
  `build.cmd`).

IFC sample models are not in this repository; they are in
[gaeco `demodata/IFC/models`](https://github.com/gaeco-ekkodale/gaeco/tree/main/demodata/IFC/models) (Git LFS).

## Screenshots of the user guide

`docs/user/images/tooling/shots.mjs` (Playwright) takes the images in `docs/user/images/` by driving a
running platform: login at the PluginHost, release in Verwaltung, booking, Meine Buchungen, Navigation. It
needs a fresh platform with RoomBooking and the HQ demo model uploaded, with nothing released and
nothing booked (not after `start.bat demo`); it releases, books and cancels on the way, so set the
platform up again after a run. Node.js 20+.

```bash
cd docs/user/images/tooling
npm install
npm run install-browser   # once
npm run shots
```

Environment (optional): `GAECO_URL` (default `http://localhost:5000`), `GAECO_USER` / `GAECO_PASSWORD`
(`admin` / `admin`), `DOCS_BUILDING` (`ekkodale Headquarter`), `DOCS_ROOM_X/Y` and `DOCS_START_X/Y`
(the click points on the map for the room to book and the start room of the route).
`22-instance-viewer-buchung.png` is not generated.

## Troubleshooting

- **No buildings**: no use case assigned, or the use case lacks the read rights
  ([setup](../user/07-setup.md#rights-in-the-use-case)); `python -I tools/rights-roombooking.py check`
  reports what it may read.
- **Building without floor plan**: `GET /buildings/` shows `geometry_status` and `geometry_error`;
  check the S3 access and that the IFC model has spaces.
- **Start over**: [Setup](../user/07-setup.md#rebuilding-the-projection) rebuilds the projection and
  keeps the bookings.
