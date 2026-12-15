# Interfaces

## Kafka

Kafka login: SASL/OAUTHBEARER as `app-room-booking` with the scope `kafka`. Consumer groups are
`app-room-booking.<purpose>`. Without `KAFKA_ADDRESS` the readers and the publisher do not start (tests,
local UI work).

| Topic | Direction | What |
|---|---|---|
| `ekkodale.gaeco.core-use-case.public.usecases` | read | The use cases, from the start on every start, kept in memory |
| `ekkodale.gaeco.graph.public.<useCaseId>.current` | read | The state of each use case assigned to the app |
| `ekkodale.gaeco.app-ifc-importer.public.files` | read | The IFC uploads (key = upload id); the file itself comes from the platform's S3 store |
| `ekkodale.gaeco.app-room-booking.public.spaces` | write | Compacted, `SpaceSettingsChanged`, key = room or desk id: the full state when the effective `IsBookable` / `IsOpenPlan` / `IsActive` changes |
| `ekkodale.gaeco.app-room-booking.public.bookings` | write | `cleanup.policy=delete`, 7 days; `BookingCreated`, `BookingChanged`, `BookingCancelled`, key = room or desk id |

The app writes nothing to the graph and has no inbox.

**Events.** Changes are written to `outbox_events` in the transaction of the change; `OutboxPublisher`
sends them in order (idempotent producer, at least once), woken by the commit. Payloads are PascalCase
with `Kind`, the graph node ids, `GlobalId`, `UseCaseId`; bookings add `BookingId`, `Status`,
`StartTime`, `EndTime`. CloudEvents headers (`ce_type`, `ce_id`, `ce_source=app-room-booking`, …).
No personal data: no user, title or notes.

## API

OpenAPI at `/swagger`, health at `/health`. Every endpoint needs a token of the realm with
`app-room-booking` in `aud` (the PluginHost exchanges the user's token for it); users are created from
the token. Admin endpoints need the client role `admin` (`resource_access.app-room-booking.roles`).

| Path | What |
|---|---|
| `GET /me` | The caller, with the role (`admin` or `user`) |
| `GET /use-cases/assigned` | Assigned use cases; starts readers of use cases assigned since |
| `/buildings/…` | Buildings, storeys (`/{id}/levels`), `GET /{id}/occupancy` (storeys, rooms, desks with `free` and the caller's booking for a window), `POST /import` of an IMDF zip (admin, at most 50 MB) |
| `/rooms/…`, `/desks/…` | Rooms and desks; changes are admin only |
| `/bookings/…` | Create, `batch`, `me`, `availability`, change, cancel |
| `GET /spaces/by-node/{nodeId}` | The room or desk of a graph node, for the viewer, with whether and why not it can be booked |
| `/admin/…` | Release and booking-mode settings per building, storey, room and furniture |
| `/hubs/progress` | SignalR (JSON protocol), `ProgressChanged` with the streams `useCases`, `graph`, `ifcFiles`, `floorPlans`; no login |
