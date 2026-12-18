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
- The CI build (`build/`, `_pipeline/`) is not part of the public repository.

IFC sample models are not in this repository; they are in
[gaeco `demodata/IFC/models`](https://github.com/gaeco-ekkodale/gaeco/tree/main/demodata/IFC/models) (Git LFS).

## Screenshots of the user guide

The screenshots in `docs/user/images/` are taken on an internal test instance with an internal tool; only the
sign-in page is part of the public repository.

## Troubleshooting

- **No buildings**: no use case assigned, or the use case lacks the read rights
  ([setup](../user/07-setup.md#rights-in-the-use-case)); `python -I tools/rights-roombooking.py check`
  reports what it may read.
- **Building without floor plan**: `GET /buildings/` shows `geometry_status` and `geometry_error`;
  check the S3 access and that the IFC model has spaces.
- **Start over**: [Setup](../user/07-setup.md#rebuilding-the-projection) rebuilds the projection and
  keeps the bookings.
