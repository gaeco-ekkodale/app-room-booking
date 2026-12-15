# Using RoomBooking

RoomBooking adds two entries to the gaeco menu and a viewer:

- **Raumbuchung** (room booking): book rooms and desks for a time window, manage your bookings and,
  for admins, decide what can be booked.
- **Navigation**: the floor plan of a building, booking on the map and routes from room to room,
  across storeys.
- **Buchung** (booking): a tab in the viewer bar that books the room or desk selected in any app.

The app's interface is in German; this guide names the German labels and says what they mean.

Buildings, storeys, rooms and furniture come from the gaeco building graph: from an uploaded IFC
model or created by hand. RoomBooking keeps no room list of its own; an admin decides in RoomBooking
what of it may be booked.

- **Nothing is bookable by default.** A room becomes bookable once an admin releases it, so toilets,
  corridors and storage rooms never show up.
- **Open-plan rooms are booked per desk**, other rooms as a whole.
- **No floor plan needed.** Raumbuchung works with tables. The map in Navigation appears once an IFC
  model was published for the building.

How to log in, use cases and rights are covered in the
[gaeco user guide](https://github.com/gaeco-ekkodale/gaeco/tree/main/docs/user).

## Pages

- [Getting started](01-getting-started.md): logging in, the menu entries, building, time window and tabs
- [Booking rooms and desks](02-booking.md): availability, booking one or several places, cancelling, the viewer tab Buchung
- [My bookings](03-my-bookings.md): your bookings and their notes
- [Navigation](04-navigation.md): the floor plan, booking on the map, routes
- [Administration (for admins)](05-administration.md): releasing rooms and desks
- [Questions and answers](06-questions-and-answers.md): common problems
- [Setting up RoomBooking](07-setup.md): for platform admins: use case, rights, release, checks, rebuilding
