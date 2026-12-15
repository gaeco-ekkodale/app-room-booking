# Administration (for admins)

In the tab **Verwaltung** an admin decides per building **what can be booked**. Only users with the
role `admin` of the app `app-room-booking` see the tab (the group `Admin` has it).

**Nothing is bookable until it is released**, also rooms that are added to gaeco later. All settings
stay when the building is updated in gaeco or a new IFC model is uploaded.

## Defaults of the building

1. **Alle Räume automatisch freigeben** (release all rooms automatically): off by default, then a room
   is bookable once it is released below. On: every room is released unless it is explicitly locked,
   also new ones.
2. **Möbel am Namen als Arbeitsplatz erkennen** (recognise desks by name): furniture named "Tisch…",
   "Schreibtisch…", "Desk…", "Arbeitsplatz…" or "Workstation…" counts as a bookable desk in released
   rooms (marked *(Muster)*, pattern). Off: only furniture explicitly set to desk.
3. **Alle Räume freigeben / Alle sperren** (release all / lock all) for a whole storey.

## Rooms

Each row is a room with two settings:

| Column | Choices | Meaning |
| --- | --- | --- |
| **Freigabe** (release) | *Freigegeben* / *Gesperrt* / *Auto* (released / locked / auto) | Auto follows "Alle Räume automatisch freigeben". |
| **Buchungsart** (booking mode) | *Nur Arbeitsplätze (Großraum)* / *Ganzer Raum* / *Auto* (desks only / whole room / auto) | Auto: open plan as soon as the room holds a bookable desk. |

With *Auto*, the brackets show what it currently comes to.

## Furniture as desks

The triangle in front of a room unfolds its furniture. Furniture without a room is listed under
*Möbel ohne Raumzuordnung* at the end of the storey.

Per piece: *Arbeitsplatz* / *Kein Arbeitsplatz* / *Auto* (desk / no desk / auto, following the name
pattern). This makes, for example, a bistro table bookable or excludes a wrongly named table.

## Changing several at once

Tick rooms and furniture on the left, or all of a storey with the box in the table header. A bar with
the matching actions appears:

| Selection | Actions |
| --- | --- |
| rooms only | release, lock, release auto, desks only, whole room, booking mode auto |
| furniture only | desk, no desk, auto |
| rooms and furniture | release / desk, lock / no desk, auto |

## Existing bookings

Locking or removing a place cancels **no** bookings. The people concerned see the note
*Platz gesperrt* or *Platz existiert nicht mehr* in [My bookings](03-my-bookings.md) and decide themselves.

## Where buildings, rooms and furniture come from

From the gaeco building graph: from an IFC model published for a building in the **IFC Importer**
(with floor plan), or from nodes created by hand or with **Excel Import** (without floor plan, then
booking in tables only). Changes there appear in RoomBooking within seconds.
