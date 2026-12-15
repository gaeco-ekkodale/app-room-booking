# Questions and answers

**A building shows no rooms ("In diesem Gebäude ist noch nichts zur Buchung freigegeben").**
Nothing in the building is released yet; an admin releases rooms in
[Administration](05-administration.md). *Im gewählten Zeitraum ist nichts frei* means the
filter *Nur freie anzeigen* is on and everything is taken.

**It says "Der Raumbuchung ist noch kein Use Case zugewiesen" (no use case assigned).**
RoomBooking shows only buildings of use cases assigned to it in Platform Config. An admin assigns one
there; then open Raumbuchung or Navigation again.

**A building is missing in Navigation.**
Navigation shows only buildings with a floor plan, which needs an IFC model with spaces published in
the IFC Importer. Booking still works in Raumbuchung.

**A room's area shows "—".**
The IFC model has no net floor area (`NetFloorArea`) for the space. Export the base quantities with
the IFC (in Revit: "Export base quantities").

**I cannot book an open-plan room as a whole.**
Open-plan rooms are booked per desk. An admin can set the booking mode to *Ganzer Raum*.

**Booking several places fails.**
One of them is taken or locked meanwhile; the message names it. Nothing was booked: adjust the
selection and book again.

**Navigation says "Kein Weg gefunden".**
The IFC model lacks a connection through doors or stairs between start and destination. Pick another
start (for example a corridor); only a model with doors and stairs fixes it for good.

**What is under "Technische Details"?**
Identifiers for experts: the node in the building graph and the IFC GlobalId of a room or desk, and
for errors the service's original message. Booking does not need them.

**I am an admin but see no tab "Verwaltung".**
Your login needs the role `admin` of `app-room-booking` (the group `Admin` has it). Log out and in
again; if that does not help, have the assignment checked in Keycloak.
