# Data model

## Tables

PostgreSQL 18 (`room-booking-postgres`):

| Tables | Content | Derived |
|---|---|---|
| `buildings`, `levels`, `rooms`, `desks` | What can be booked, with shapes | from graph and IFC model |
| admin columns on them (`rooms_bookable_default`, `desks_by_pattern`, `*_override`) | What an admin released or locked | no, back them up |
| `bookings`, `users` | Bookings and the people who made them | no, back them up |
| `outbox_events` | Events and whether they were published | no, needed until published |
| `state_nodes`, `state_relations`, `state_checkpoints`, `graph_nodes`, `graph_relations` | State per use case with read positions, and the merged graph | yes |
| `ifc_models` | IFC file per upload and its conversion status | yes |

Migrations are in `Server/alembic/versions`; the container runs `alembic upgrade head` at start.

## Booking rules

- A booking has either `room_id` or `desk_id` (check constraint).
- Confirmed bookings of one room or desk never overlap: exclusion constraints
  `ex_booking_room_overlap` / `ex_booking_desk_overlap` (`btree_gist`), and row locks for a room booked
  whole against a desk in it. A conflict is a 409.
- A room with bookable desks (open plan) is booked per desk only; admins can pin the mode.
- Nothing is bookable until an admin releases it (per building, storey, room, desk; the effective
  state is computed in `app.services.space_rules.apply_rules`). Locking keeps existing bookings.
- Times without a zone count as UTC. Title up to 255 characters, notes up to 2000.
- `POST /bookings/batch` books up to 100 places in one transaction, all or none; a 409 lists each
  place that failed.
