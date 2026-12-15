# Room Booking

Books rooms and desks of the buildings in the gaeco graph and guides people to them on an
indoor map. The package adds two entries to the gaeco menu and a viewer to the shell's viewer bar,
all plugins of the app `app-room-booking`:

| Plugin | What it does |
|---|---|
| **Raumbuchung** | Book, change and cancel rooms and desks from lists. Works for every building in the graph, also without floor plans. |
| **Navigation** | Indoor map with storey switcher and routing, for buildings whose IFC model was uploaded with the IFC Importer. |
| **Buchung** (viewer) | Books the room or desk selected in any app. |

## Installation

1. Install the package from the App Registry. The `-local` variant runs on a developer machine
   with published ports and working defaults.
2. The API is reachable at `roombooking.api.${DOMAIN}`. `DOMAIN`, Keycloak, Kafka and the S3
   access to the IFC files are shared variables of the environment.
3. Users with the client role `admin` of `app-room-booking` (the group `Admin` has it) administer
   rooms, desks and all bookings. A use case must be allowed to read the buildings.

## Services

| Service | Purpose |
|---|---|
| `room-booking-postgres` | Bookings, users and the projection of the graph (PostgreSQL 18) |
| `room-booking-server` | REST API (Python, FastAPI); reads the use cases, their state topics and the IFC files |
| `room-booking-client` | Plugin "Raumbuchung" |
| `room-booking-navigation-client` | Plugin "Navigation" (same image) |
| `room-booking-viewer` | Viewer "Buchung" (same image) |

Documentation: https://github.com/gaeco-ekkodale/app-room-booking/tree/main/docs
