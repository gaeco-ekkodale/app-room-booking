# Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
#
# This file is part of the gaeco platform system.
#
# Use of this file is governed by the terms of the license
# in LICENSE.md at the root of this repository.
# Unauthorized copying, modification, distribution, or use of this file,
# via any medium, is strictly prohibited except as expressly permitted
# under that license.

"""Demo data of RoomBooking: bookable rooms and desks in ekkodale Headquarter, and bookings of the admin.

Runs through start.bat demo (or start-all.bat) after the core demo seed, see the developer docs
"Demo data of an app".

RoomBooking writes nothing to the graph. It shows the buildings, storeys, rooms and furniture its use
cases may read; the core demo seed gives the demo use case write (so read) rights on the classes of the
HQ model. The seed

1. waits until RoomBooking shows the HQ building with the rooms of ROOMS,
2. releases those rooms for booking (admin settings), unless they are released: the open-plan office is
   booked per desk, the meeting rooms as a whole,
3. books for the admin user on the next working day what BOOKINGS lists, unless the admin has a
   future booking with that title at that place. Once those dates have passed, a run books the next
   working day again.
"""
import os
from datetime import date, datetime, time, timedelta, timezone

os.environ.setdefault("KEYCLOAK_CLIENT_ID", "app-room-booking")
import gaeco_demo as g  # noqa: E402

ROOMBOOKING = os.environ.get("ROOMBOOKING_URL", "http://room-booking-server").rstrip("/")
BUILDING = "ekkodale Headquarter"

# Room (long name in the IFC model) -> admin settings: bookable, open plan (booked per desk) or auto.
ROOMS = {
    "Großraum": {"bookable": "yes", "open_plan": "auto"},
    "Besprechung / Server": {"bookable": "yes", "open_plan": "no"},
    "Meeting upstairs": {"bookable": "yes", "open_plan": "auto"},
}

# (title, room long name, desk name or None for the whole room, start hour, end hour), local time.
BOOKINGS = [
    ("Arbeitsplatz", "Großraum", "Tisch 1600x1100 #2425476", 8, 17),
    ("Teammeeting", "Meeting upstairs", None, 9, 10),
    ("Projektbesprechung", "Besprechung / Server", None, 13, 14),
]


def local_zone():
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo("Europe/Berlin")
    except Exception:  # no time zone data in the image
        return timezone(timedelta(hours=1))


def next_working_day():
    day = date.today() + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return day


def settings_with_rooms(admin, graph_node):
    """The admin settings of the building once RoomBooking shows it with every room of ROOMS. Asks for the
    assigned use cases first, as the client does: RoomBooking starts reading a use case assigned after its
    start only then."""
    def attempt():
        status, assigned = g.call("GET", f"{ROOMBOOKING}/use-cases/assigned", admin.get())
        if status != 200:
            return "wait", f"GET /use-cases/assigned: HTTP {status} {g.short(assigned)}"
        status, buildings = g.call("GET", f"{ROOMBOOKING}/buildings/", admin.get())
        if status != 200:
            return "wait", f"GET /buildings/: HTTP {status} {g.short(buildings)}"
        building = next((b for b in buildings if b.get("graph_node_id") == graph_node), None)
        if building is None:
            return "wait", "RoomBooking does not show the building yet (assigned? may the use case read it?)"
        status, settings = g.call("GET", f"{ROOMBOOKING}/admin/buildings/{building['id']}", admin.get())
        if status != 200:
            return "wait", f"GET /admin/buildings: HTTP {status} {g.short(settings)}"
        rooms = {room["long_name"] for level in settings["levels"] for room in level["rooms"]}
        missing = sorted(set(ROOMS) - rooms)
        if missing:
            return "wait", f"rooms not there yet: {', '.join(missing)} (may the use case read IfcSpace?)"
        return settings

    return g.wait_until(f"{BUILDING} in RoomBooking", attempt)


def rooms_by_name(settings):
    return {room["long_name"]: room for level in settings["levels"] for room in level["rooms"]}


def main():
    admin = g.Admin(["core-use-case", "core-instance", "app-room-booking"])
    use_case = g.use_case_id(admin)
    building = g.find_node(admin, use_case, BUILDING, "Building")
    g.wait_for_http("the RoomBooking server", f"{ROOMBOOKING}/health")
    settings = settings_with_rooms(admin, building["id"])

    g.log("Rooms released for booking:")
    for name, wanted in ROOMS.items():
        room = rooms_by_name(settings)[name]
        change = {key: value for key, value in wanted.items() if room[key] != value}
        if change:
            status, settings = g.call("PATCH", f"{ROOMBOOKING}/admin/rooms/{room['id']}", admin.get(), body=change)
            if status != 200:
                raise SystemExit(f"ERROR: releasing the room {name} failed with HTTP {status}: {g.short(settings)}")
        # A room booked as a whole offers no desks of its own.
        desks = [d for d in rooms_by_name(settings)[name]["furniture"] if d["is_bookable"]] \
            if wanted["open_plan"] == "no" else []
        for desk in desks:
            status, settings = g.call("PATCH", f"{ROOMBOOKING}/admin/furniture/{desk['id']}", admin.get(),
                                      body={"bookable": "no"})
            if status != 200:
                raise SystemExit(f"ERROR: locking the desk {desk['name']} failed with HTTP {status}: {g.short(settings)}")
        g.log(f"  {name}: {'released' if change or desks else 'there'}")

    status, mine = g.call("GET", f"{ROOMBOOKING}/bookings/me", admin.get())
    if status != 200:
        raise SystemExit(f"ERROR: GET /bookings/me answered HTTP {status}: {g.short(mine)}")
    now = datetime.now(timezone.utc)
    booked = {(b["title"], b["room_id"], b["desk_id"]) for b in mine
              if b["status"] == "confirmed" and datetime.fromisoformat(b["end_time"].replace("Z", "+00:00")) > now}

    day, zone = next_working_day(), local_zone()
    rooms = rooms_by_name(settings)
    g.log(f"Bookings of {os.environ.get('DEMO_ADMIN_USER', 'admin')}:")
    for title, room_name, desk_name, start, end in BOOKINGS:
        room = rooms[room_name]
        if desk_name is None:
            target = {"room_id": room["id"], "desk_id": None}
        else:
            desk = next((d for d in room["furniture"] if d["name"] == desk_name), None)
            if desk is None:
                raise SystemExit(f"ERROR: the room {room_name} has no furniture '{desk_name}'.")
            target = {"room_id": None, "desk_id": desk["id"]}
        place = f"{room_name}" + (f", {desk_name}" if desk_name else "")
        if (title, target["room_id"], target["desk_id"]) in booked:
            g.log(f"  {title} ({place}): there")
            continue
        body = {k: v for k, v in target.items() if v is not None} | {
            "title": title,
            "start_time": datetime.combine(day, time(start), zone).isoformat(),
            "end_time": datetime.combine(day, time(end), zone).isoformat(),
        }
        status, answer = g.call("POST", f"{ROOMBOOKING}/bookings/", admin.get(), body=body)
        if status == 409:
            g.log(f"  {title} ({place}): the place is taken on {day}, left out")
            continue
        if status != 201:
            raise SystemExit(f"ERROR: the booking {title} failed with HTTP {status}: {g.short(answer)}")
        g.log(f"  {title} ({place}): booked for {day}, {start}:00-{end}:00")

    g.log(f"Demo data of RoomBooking in '{g.USE_CASE}' for {building['name']}: {len(ROOMS)} rooms, {len(BOOKINGS)} bookings.")


if __name__ == "__main__":
    main()
