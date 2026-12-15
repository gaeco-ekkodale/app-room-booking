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
import { defaultWindow, fromIsoRange, localToIso, toIsoRange } from './timeWindow'

describe('defaultWindow', () => {
  it('starts at the next half hour and lasts one hour', () => {
    expect(defaultWindow(new Date(2026, 10, 2, 9, 10))).toEqual({
      date: '2026-11-02',
      from: '09:30',
      to: '10:30',
    })
    expect(defaultWindow(new Date(2026, 10, 2, 9, 40))).toEqual({
      date: '2026-11-02',
      from: '10:00',
      to: '11:00',
    })
  })

  it('moves late evenings to the next morning', () => {
    expect(defaultWindow(new Date(2026, 10, 2, 22, 50))).toEqual({
      date: '2026-11-03',
      from: '08:00',
      to: '09:00',
    })
    // The next half hour is past midnight here.
    expect(defaultWindow(new Date(2026, 10, 2, 23, 45))).toEqual({
      date: '2026-11-03',
      from: '08:00',
      to: '09:00',
    })
    expect(defaultWindow(new Date(2026, 10, 30, 23, 45))).toEqual({
      date: '2026-12-01',
      from: '08:00',
      to: '09:00',
    })
  })
})

describe('toIsoRange', () => {
  it('converts the local window to ISO timestamps', () => {
    const range = toIsoRange({ date: '2026-11-02', from: '09:00', to: '10:30' })
    expect(range).not.toBeNull()
    expect(new Date(range!.end).getTime() - new Date(range!.start).getTime()).toBe(90 * 60 * 1000)
  })

  it('rejects empty or inverted windows', () => {
    expect(toIsoRange({ date: '2026-11-02', from: '10:00', to: '10:00' })).toBeNull()
    expect(toIsoRange({ date: '2026-11-02', from: '11:00', to: '10:00' })).toBeNull()
    expect(toIsoRange({ date: '', from: '09:00', to: '10:00' })).toBeNull()
  })
})

describe('fromIsoRange', () => {
  it('gives back the window an ISO range was made from', () => {
    const window = { date: '2026-11-12', from: '14:00', to: '16:30' }
    const range = toIsoRange(window)!

    expect(fromIsoRange(range.start, range.end)).toEqual(window)
  })
})

describe('times sent to the service', () => {
  // The service reads a time without a zone as UTC; every time the client sends carries one.
  const withZone = /T\d{2}:\d{2}:\d{2}\.\d{3}Z$/

  it('sends the window as UTC instants with their zone', () => {
    const range = toIsoRange({ date: '2026-11-24', from: '10:00', to: '11:00' })!
    expect(range.start).toMatch(withZone)
    expect(range.end).toMatch(withZone)
    expect(range.start).toBe(new Date(2026, 10, 24, 10, 0).toISOString())
  })

  it('sends the times of the booking dialog as UTC instants of the local time', () => {
    expect(localToIso('2026-11-24T10:00')).toBe(new Date(2026, 10, 24, 10, 0).toISOString())
    expect(localToIso('2026-11-24T10:00')).toMatch(withZone)
    expect(localToIso('')).toBeNull()
  })
})
