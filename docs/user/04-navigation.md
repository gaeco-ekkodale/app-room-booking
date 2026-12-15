# Navigation

**Navigation** shows the floor plan of a building. Only buildings with a floor plan appear: a
building gets one once an IFC model with spaces was published for it in the **IFC Importer**. The
plan comes from the IFC model, the rooms and desks on it from the gaeco building graph.

1. **Building**. The map moves to it and shows the storey closest to the ground; switch the
   **storey** on the left. Storeys are stacked as in the building, the top one at the top.
2. **Time window**, as in Raumbuchung. The map shows what is free in it; the booking dialog takes it
   over.
3. **Mode**: *Buchen* (click a desk or room to book it) or *Wegführung* (route from room to room).
4. **Legend**: all furniture of the storey is drawn; desks and rooms booked as a whole by their status
   in the window: green free (click to book), red taken, blue booked by you, grey furniture that is
   not bookable.

**Zur Raumbuchung** and **Meine Buchungen** at the top right go back to Raumbuchung with the same
building and window.

## Your bookings on the map

On the left, *Meine Buchungen* lists your upcoming bookings in this building, the next one first.

- A **click** jumps to it: to the desk (outlined) or to the room, also on another storey.
- The **bin** (on hover) or a **right click** → *Buchung stornieren* cancels after a confirmation bar
  at the bottom of the map.

## Booking on the map

**A desk**: in mode *Buchen*, click a green desk; the booking dialog opens with the window from the
header. Afterwards the desk is blue. Red, blue and grey furniture cannot be clicked; a click on it
hits the room below.

**A room**: in mode *Buchen*, click a room. A panel on the right shows area, capacity and the status in
the window: *Jetzt buchen* (book now) for a room, or for an open-plan room the list of its bookable
desks with their status. In the dialog, check the availability, optionally enter a title and book.

Corridors, stairs and toilets cannot be booked; a room an admin did not release says *Dieser Raum ist
nicht zur Buchung freigegeben*. **Technische Details** (technical details, folded) at the bottom of
the panel shows the room's node in the building graph and its IFC GlobalId.

## From the list to the map

**Auf Karte zeigen** in Raumbuchung opens Navigation with the room as destination and the window of
the list; **Weg zum Platz** in *Meine Buchungen* does the same for a booked place.

## Routes

1. Switch to mode **Wegführung** (already on when you come from the list).
2. Click the **start**, then the **destination**: a room or a desk each. To a desk the route leads to
   the desk itself, otherwise to the middle of the room. The destination may be on another storey:
   switch the storey. Coming from *Weg zum Platz*, the destination is set and the start field asks
   *Wo bist du?* (where are you?): pick the storey and click the room you are in, for example the
   entrance.
3. The route is drawn. The line *Weg: … Räume · … Geschosse* (route: rooms, storeys) lists it storey
   by storey; a click on a storey in the list shows that part on the map. Routes go through doors and
   over stairs.
4. **Auswahl zurücksetzen** (reset selection) starts a new route.

*Kein Weg gefunden* (no route found): the model has no connection through doors or stairs between
start and destination.
