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
import type { BuildingOccupancy, DeskOccupancy, RoomOccupancy } from '../types'
import {
  bookingSubject,
  categoryLabel,
  count,
  formatWindow,
  levelLabel,
  occupancyFacts,
  placePath,
  placesTaken,
} from './labels'

describe('category label', () => {
  it('names a category in German', () => {
    expect(categoryLabel('room.conferenceroom')).toBe('Besprechungsraum')
    expect(categoryLabel('restroom')).toBe('WC')
  })

  it('never shows a technical category', () => {
    expect(categoryLabel('room.something.new')).toBe('Raum')
    expect(categoryLabel(null)).toBe('Raum')
  })
})

describe('level label', () => {
  it('uses the name from the model', () => {
    expect(levelLabel({ name: 'OG 1', ordinal: 1 })).toBe('OG 1')
  })

  it('falls back to the short name, then to the storey number', () => {
    expect(levelLabel({ name: ' ', short_name: 'OG1', ordinal: 1 })).toBe('OG1')
    expect(levelLabel({ name: null, ordinal: -1 })).toBe('Geschoss -1')
  })
})

describe('place path', () => {
  it('reads from the building down to the place and skips what is missing', () => {
    expect(placePath('Musterhaus', 'OG 1', null, '2.14 · Open Space')).toBe('Musterhaus › OG 1 › 2.14 · Open Space')
    expect(placePath(undefined, '')).toBe('')
  })
})

describe('format window', () => {
  it('shows day and times of one day', () => {
    // 2026-11-24 is a Tuesday; local times, as the form enters them.
    expect(formatWindow(new Date(2026, 10, 24, 10, 0).toISOString(), new Date(2026, 10, 24, 11, 30).toISOString())).toBe(
      'Di., 24.11., 10:00–11:30',
    )
  })

  it('names both days over midnight', () => {
    const text = formatWindow(new Date(2026, 10, 24, 22, 0).toISOString(), new Date(2026, 10, 25, 6, 0).toISOString())
    expect(text).toBe('Di., 24.11., 22:00 – Mi., 25.11., 06:00')
  })

  it('stays empty for an invalid time', () => {
    expect(formatWindow('kaputt', '2026-11-24T10:00:00Z')).toBe('')
  })
})

describe('booking subject', () => {
  it('names a desk with its room, a room by number and name', () => {
    expect(bookingSubject({ desk_name: 'Tisch 3', room_name: '2.14', room_long_name: 'Open Space' })).toBe(
      'Tisch 3 (2.14 · Open Space)',
    )
    expect(bookingSubject({ room_name: '1.01', room_long_name: 'Besprechung' })).toBe('1.01 · Besprechung')
    expect(bookingSubject({ desk_name: 'Tisch 9' })).toBe('Tisch 9')
    expect(bookingSubject({})).toBe('Buchung')
  })
})

describe('occupancy facts', () => {
  const desk = (id: string, over: Partial<DeskOccupancy> = {}): DeskOccupancy => ({
    id,
    name: id,
    free: true,
    my_booking_id: null,
    ...over,
  })
  const room = (id: string, over: Partial<RoomOccupancy> = {}): RoomOccupancy => ({
    id,
    name: id,
    long_name: null,
    area: null,
    capacity: null,
    is_open_plan: false,
    has_geometry: true,
    free: true,
    my_booking_id: null,
    desks: [],
    ...over,
  })
  const building = (levels: BuildingOccupancy['levels']): BuildingOccupancy => ({
    building_id: 'b',
    building_name: 'Musterhaus',
    has_geometry: true,
    start_time: '',
    end_time: '',
    levels,
  })

  it('counts rooms booked whole and desks, and what is free or mine', () => {
    const facts = occupancyFacts(
      building([
        {
          id: 'l0',
          name: 'EG',
          ordinal: 0,
          rooms: [
            room('1.01', { free: false }),
            room('Open Space', { is_open_plan: true, free: true, desks: [desk('T1'), desk('T2', { free: false, my_booking_id: 'x' })] }),
          ],
          desks: [desk('T9')],
        },
        { id: 'l1', name: 'OG 1', ordinal: 1, rooms: [], desks: [] },
      ]),
    )
    // The open-plan room is no place of its own; the empty storey does not count.
    expect(facts).toEqual({ levels: 1, rooms: 1, desks: 3, free: 2, mine: 1 })
  })
})

describe('places taken', () => {
  const room = (over: Partial<RoomOccupancy>): RoomOccupancy => ({
    id: 'r',
    name: 'r',
    long_name: null,
    area: null,
    capacity: null,
    is_open_plan: false,
    has_geometry: true,
    free: true,
    my_booking_id: null,
    desks: [],
    ...over,
  })
  const occupancy: BuildingOccupancy = {
    building_id: 'b',
    building_name: 'Musterhaus',
    has_geometry: true,
    start_time: '',
    end_time: '',
    levels: [
      {
        id: 'l0',
        name: 'EG',
        ordinal: 0,
        rooms: [
          room({ id: 'r1', name: '1.01', free: false }),
          room({
            id: 'r2',
            name: '2',
            is_open_plan: true,
            desks: [
              { id: 'd1', name: 'Tisch 1', free: false, my_booking_id: null },
              { id: 'd2', name: 'Tisch 2', free: true, my_booking_id: null },
              { id: 'd3', name: 'Tisch 3', free: false, my_booking_id: 'mine' },
            ],
          }),
        ],
        desks: [{ id: 'd9', name: 'Tisch 9', free: false, my_booking_id: null }],
      },
    ],
  }

  it('finds the selected places someone else has booked meanwhile', () => {
    const keys = ['room:r1', 'desk:d1', 'desk:d2', 'desk:d3', 'desk:d9', 'desk:gone']
    expect(placesTaken(occupancy, keys)).toEqual([
      { key: 'room:r1', name: '1.01' },
      { key: 'desk:d1', name: 'Tisch 1' },
      { key: 'desk:d9', name: 'Tisch 9' },
    ])
  })
})

describe('count', () => {
  it('uses singular and plural', () => {
    expect(count(1, 'Arbeitsplatz', 'Arbeitsplätze')).toBe('1 Arbeitsplatz')
    expect(count(0, 'Arbeitsplatz', 'Arbeitsplätze')).toBe('0 Arbeitsplätze')
  })
})
