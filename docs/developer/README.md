# app-room-booking: developer documentation

app-room-booking books rooms and desks of the buildings in the gaeco graph and guides people to them on
an indoor map: two menu entries (Raumbuchung, Navigation) and a viewer (Buchung), all served by one
Python service with its own PostgreSQL database.

- [Architecture](01-architecture.md): parts, frontends, data flow from Kafka to bookable rooms and floor plans
- [Interfaces](02-interfaces.md): Kafka topics read and written, events, REST API, progress hub
- [Data model](03-data-model.md): tables, what is derived and what to back up, booking rules
- [Configuration](04-configuration.md): package variables, service settings, client variables, labels
- [Development](05-development.md): server without Docker, tests, screenshots, troubleshooting
- [Server/ifc2imdf/README.md](../../Server/ifc2imdf/README.md): the IFC to IMDF converter
