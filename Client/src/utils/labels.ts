// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import type { BuildingOccupancy } from '../types'
import { roomLabel } from './roomLabel'

// The words people use for what the graph calls IfcBuildingStorey, IfcSpace and a bookable
// IfcFurniture: Geschoss, Raum, Arbeitsplatz.

const CATEGORY_LABEL: Record<string, string> = {
  office: 'Büro',
  'room.conferenceroom': 'Besprechungsraum',
  room: 'Raum',
  lobby: 'Foyer',
  storage: 'Lager',
  corridor: 'Flur',
  stairs: 'Treppe',
  elevator: 'Aufzug',
  restroom: 'WC',
  unspecified: 'Sonstiger Bereich',
}

/** German name of a room's category (IMDF unit category): "room.conferenceroom" -> "Besprechungsraum". */
export function categoryLabel(category: string | null | undefined): string {
  if (!category) return 'Raum'
  return CATEGORY_LABEL[category] ?? 'Raum'
}

/** A storey as people read it: its name from the model, else "Geschoss <n>". */
export function levelLabel(level: { name?: string | null; short_name?: string | null; ordinal?: number | null }): string {
  return level.name?.trim() || level.short_name?.trim() || (level.ordinal != null ? `Geschoss ${level.ordinal}` : 'Geschoss')
}

/** Where a place sits in the building, outermost first: "Musterhaus › OG 1 › 2.14 · Open Space". */
export function placePath(...parts: (string | null | undefined)[]): string {
  return parts.map((p) => p?.trim()).filter(Boolean).join(' › ')
}

const pad = (n: number) => String(n).padStart(2, '0')
const WEEKDAY = ['So.', 'Mo.', 'Di.', 'Mi.', 'Do.', 'Fr.', 'Sa.']
const day = (d: Date) => `${WEEKDAY[d.getDay()]}, ${pad(d.getDate())}.${pad(d.getMonth() + 1)}.`
const time = (d: Date) => `${pad(d.getHours())}:${pad(d.getMinutes())}`

/** A booking's time in local time: "Mo., 24.11., 10:00–11:00"; over midnight with both days. */
export function formatWindow(start: string, end: string): string {
  const s = new Date(start)
  const e = new Date(end)
  if (Number.isNaN(s.getTime()) || Number.isNaN(e.getTime())) return ''
  const sameDay = s.toDateString() === e.toDateString()
  return sameDay ? `${day(s)}, ${time(s)}–${time(e)}` : `${day(s)}, ${time(s)} – ${day(e)}, ${time(e)}`
}

/** What a booking is for, as one line: "Tisch 3 (2.14 · Open Space)" or "1.01 · Besprechung". */
export function bookingSubject(b: {
  desk_name?: string | null
  room_name?: string | null
  room_long_name?: string | null
}): string {
  const room = roomLabel(b.room_name, b.room_long_name)
  if (b.desk_name) return room ? `${b.desk_name} (${room})` : b.desk_name
  return room || 'Buchung'
}

/** The bookable places of a building in a window, for the fact cards above the list. */
export type OccupancyFacts = { levels: number; rooms: number; desks: number; free: number; mine: number }

/**
 * Counts what the list shows: rooms booked as a whole, desks (in open-plan rooms and on a storey
 * without a room), how many of them are free in the window and how many are booked by me.
 */
export function occupancyFacts(data: BuildingOccupancy): OccupancyFacts {
  const facts: OccupancyFacts = { levels: 0, rooms: 0, desks: 0, free: 0, mine: 0 }
  for (const level of data.levels) {
    const desks = [...level.desks, ...level.rooms.flatMap((r) => (r.is_open_plan ? r.desks : []))]
    const rooms = level.rooms.filter((r) => !r.is_open_plan)
    if (desks.length === 0 && rooms.length === 0) continue
    facts.levels += 1
    facts.rooms += rooms.length
    facts.desks += desks.length
    for (const place of [...rooms, ...desks]) {
      if (place.my_booking_id) facts.mine += 1
      else if (place.free) facts.free += 1
    }
  }
  return facts
}

/** "1 Arbeitsplatz" / "3 Arbeitsplätze". */
export function count(n: number, one: string, many: string): string {
  return `${n} ${n === 1 ? one : many}`
}

/**
 * The places of a selection ("room:<id>" / "desk:<id>") that a fresh occupancy shows as booked by
 * someone else - for a refused batch booking that does not say which place it was.
 */
export function placesTaken(data: BuildingOccupancy, keys: string[]): { key: string; name: string }[] {
  const places = new Map<string, { name: string; free: boolean; mine: boolean }>()
  const add = (key: string, p: { name: string; free: boolean; my_booking_id: string | null }) =>
    places.set(key, { name: p.name, free: p.free, mine: !!p.my_booking_id })
  for (const level of data.levels) {
    for (const room of level.rooms) {
      add(`room:${room.id}`, room)
      room.desks.forEach((d) => add(`desk:${d.id}`, d))
    }
    level.desks.forEach((d) => add(`desk:${d.id}`, d))
  }
  return keys.flatMap((key) => {
    const place = places.get(key)
    return place && !place.free && !place.mine ? [{ key, name: place.name }] : []
  })
}
