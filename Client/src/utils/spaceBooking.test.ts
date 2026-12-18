// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { describe, expect, it } from 'vitest'
import type { SpaceAtNode } from '../types'
import { spaceState, spaceTitle } from './spaceBooking'

const RANGE = { start: '2026-11-09T08:00:00.000Z', end: '2026-11-09T09:00:00.000Z' }

const desk = (over: Partial<SpaceAtNode> = {}): SpaceAtNode => ({
  kind: 'desk',
  id: 'd1',
  name: 'Tisch A',
  room_id: 'r1',
  room_name: '1',
  room_long_name: 'Großraum',
  level_id: 'l0',
  level_name: 'EG',
  building_id: 'b1',
  building_name: 'Musterhaus',
  bookable: true,
  reason: null,
  free: true,
  my_booking_id: null,
  ...over,
})

describe('space state', () => {
  it('offers a free, released place for booking', () => {
    expect(spaceState(desk(), RANGE)).toEqual({ kind: 'free' })
  })

  it('says busy without naming anybody', () => {
    expect(spaceState(desk({ free: false }), RANGE).kind).toBe('busy')
  })

  it('shows the own booking to cancel, even when the place was locked since', () => {
    const state = spaceState(desk({ free: false, my_booking_id: 'b9', bookable: false }), RANGE)
    expect(state).toEqual({ kind: 'mine', bookingId: 'b9' })
  })

  it('gives the reason a place cannot be booked', () => {
    const state = spaceState(desk({ kind: 'room', bookable: false, reason: 'open_plan' }), RANGE)
    expect(state).toEqual({ kind: 'refused', message: expect.stringContaining('Arbeitsplatz') })
  })

  it('asks for a window, and knows when a node is no place', () => {
    expect(spaceState(desk(), null).kind).toBe('window')
    expect(spaceState(null, RANGE).kind).toBe('unknown')
  })
})

describe('space title', () => {
  it('names a desk with its room, storey and building', () => {
    expect(spaceTitle(desk())).toEqual({ title: 'Tisch A', location: '1 · Großraum · EG · Musterhaus' })
  })

  it('names a room by number and name', () => {
    const room = desk({ kind: 'room', name: '8', room_name: '8', room_long_name: 'Meeting' })
    expect(spaceTitle(room)).toEqual({ title: '8 · Meeting', location: 'EG · Musterhaus' })
  })
})
