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
import { bookingLink, navigationLink, windowFromQuery } from './routing'

describe('navigationLink', () => {
  it('carries the building, the room and the window to the map', () => {
    const link = navigationLink({
      buildingId: 'b1',
      roomId: 'r1',
      window: { date: '2026-11-12', from: '14:00', to: '16:30' },
    })

    expect(link).toBe('/room-navigation?building=b1&room=r1&date=2026-11-12&from=14%3A00&to=16%3A30')
  })
})

describe('bookingLink', () => {
  it('opens my bookings of a building in a window', () => {
    const link = bookingLink({
      buildingId: 'b1',
      tab: 'mine',
      window: { date: '2026-11-12', from: '14:00', to: '16:30' },
    })

    expect(link).toBe('/room-booking?building=b1&tab=mine&date=2026-11-12&from=14%3A00&to=16%3A30')
    expect(windowFromQuery(new URLSearchParams(link.split('?')[1]))).toEqual({
      date: '2026-11-12',
      from: '14:00',
      to: '16:30',
    })
  })
})
