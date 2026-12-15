# Booking rooms and desks

## Reading the availability

Cards at the top sum up the time window: storeys, bookable rooms, desks, free in the window and, if
any, booked by you.

1. **Time window**: date, from, to. The table updates at once.
2. **Search** by room or desk name.
3. **Nur freie anzeigen** (only free ones) hides what is taken.
4. **Großraum** (open-plan room): a room booked per desk. Its row shows how many desks are free; the
   desks are listed below it.

One table per storey; a click on the storey's name folds it.

Each row has a status in the time window:

| Status | Meaning |
| --- | --- |
| *Frei* | free, can be booked |
| *Belegt* | taken by someone else |
| *Von dir gebucht* | booked by you; *Stornieren* next to it cancels |

Rooms that are not open-plan are booked **as a whole**. *Auf Karte zeigen* (show on map) opens the
room in [Navigation](04-navigation.md) when the building has a floor plan.

If the list is empty it says why: nothing matches the search, nothing is free in the window (turn
off *Nur freie anzeigen* or pick another window), or nothing in the building is released yet.

## Booking one place

Click **Buchen** (book) in the row of a room or desk. The booking dialog opens with the time window
from the header. At its top it says where the place is (building › storey › room).

1. **Von / Bis** (from / to): taken from the header, can still be changed here.
2. **Titel** (title): optional, up to 255 characters; shown in *Meine Buchungen*.
3. **Buchen** books. *Verfügbarkeit prüfen* (check availability) first shows whether the place is
   free in a changed window.

The dialog confirms with **Gebucht** (booked) what, where and when; *Schließen* closes it. The row
then shows *Von dir gebucht*:

If a booking fails, the dialog names the reason, for example that a booking cannot start in the past.
If someone else was faster, it says the place is already booked in this window, and list and map show
the place as taken at once.

## Booking several places at once

For a team: tick the places on the left, then **Ausgewählte buchen** (book selected).

- Booked directly for the window in the header, without a dialog.
- **All or nothing.** If one of the places is taken or locked meanwhile, none is booked; the message
  *Nichts gebucht* names the place and the reason and removes it from the selection. Book the rest
  again.
- Each place becomes a booking of its own and can be cancelled on its own.
- At most 100 places at once.
- Changing the building or the window clears the selection.

## Cancelling

*Stornieren* in the row of your place, or in [Meine Buchungen](03-my-bookings.md). A bar asks again
(*Abbrechen* / *Stornieren*: cancel / confirm).

## Booking from another app

When you select a desk (furniture) or a room in gaeco, for example in the Instance Viewer or in
IFClite, the viewer bar next to the app shows the tab **Buchung**. A room or desk clicked in
Navigation is selected the same way; in turn, Raumbuchung and Navigation open the building of a room
or desk selected elsewhere, and Navigation takes it as the destination.

1. Choose date and time (default: the next half hour).
2. If the place is *Frei*, optionally enter a title and click **Buchen**.
3. The tab then shows *Von dir gebucht* with **Stornieren**.

A taken place shows *Belegt* (without a name). If the place cannot be booked, the tab says why, for
example *Nicht zur Buchung freigegeben* (not released) or that desks are booked one by one in an
open-plan room. *In Raumbuchung öffnen* and *Auf Karte zeigen* open the two menu entries with the
building and window.
