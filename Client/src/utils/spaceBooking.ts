// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import type { SpaceAtNode, SpaceRefusal } from '../types'
import { roomLabel } from './roomLabel'

const REASONS: Record<SpaceRefusal, string> = {
  not_released: 'Nicht zur Buchung freigegeben – das legt ein Administrator in der Raumbuchung fest.',
  not_desk: 'Kein Arbeitsplatz – dieses Möbel ist nicht buchbar.',
  open_plan: 'Großraum: Hier wird ein einzelner Arbeitsplatz gebucht, nicht der ganze Raum.',
  whole_room: 'Dieser Raum wird als Ganzes gebucht, nicht pro Arbeitsplatz.',
  removed: 'Existiert nicht mehr im Gebäudemodell.',
}

/** What the node viewer offers for a node in a window. */
export type SpaceState =
  | { kind: 'unknown'; message: string }
  | { kind: 'refused'; message: string }
  | { kind: 'window'; message: string }
  | { kind: 'mine'; bookingId: string }
  | { kind: 'busy'; message: string }
  | { kind: 'free' }

export function spaceState(
  space: SpaceAtNode | null,
  range: { start: string; end: string } | null,
): SpaceState {
  if (!space) return { kind: 'unknown', message: 'Dieses Element ist kein buchbarer Raum und kein Arbeitsplatz.' }
  // Own booking first: it stays cancellable even when the place was locked since.
  if (range && space.my_booking_id) return { kind: 'mine', bookingId: space.my_booking_id }
  if (!space.bookable) return { kind: 'refused', message: REASONS[space.reason ?? 'not_released'] }
  if (!range) return { kind: 'window', message: 'Bitte einen gültigen Zeitraum wählen.' }
  if (space.free === false) return { kind: 'busy', message: 'Im gewählten Zeitraum belegt.' }
  return { kind: 'free' }
}

/** Heading and the line below it: a desk with its room, a room with number and name. */
export function spaceTitle(space: SpaceAtNode): { title: string; location: string } {
  const room = roomLabel(space.room_name, space.room_long_name)
  const title = space.kind === 'desk' ? space.name : room || space.name
  const where = [space.kind === 'desk' ? room : null, space.level_name, space.building_name]
  return { title, location: where.filter(Boolean).join(' · ') }
}
