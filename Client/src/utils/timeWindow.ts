// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

/** A booking window as the form edits it: local date and times ("2026-11-02", "09:00"). */
export interface TimeWindow {
  date: string
  from: string
  to: string
}

const pad = (n: number) => String(n).padStart(2, '0')

export function localDate(d: Date): string {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

function localTime(d: Date): string {
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`
}

/** Next half hour from now, one hour long; after 22:30 the window starts tomorrow at 08:00. */
export function defaultWindow(now: Date = new Date()): TimeWindow {
  const start = new Date(now)
  start.setSeconds(0, 0)
  start.setMinutes(start.getMinutes() <= 30 ? 30 : 60)
  // From 22:31 on the next half hour is 23:00 or later - or already past midnight.
  if (start.getHours() >= 23 || start.getDate() !== now.getDate()) {
    start.setTime(now.getTime())
    start.setDate(now.getDate() + 1)
    start.setHours(8, 0, 0, 0)
  }
  const end = new Date(start.getTime() + 60 * 60 * 1000)
  return { date: localDate(start), from: localTime(start), to: localTime(end) }
}

/** The form's window for an ISO range (local date and times) - for links that carry a window. */
export function fromIsoRange(start: string, end: string): TimeWindow {
  const s = new Date(start)
  const e = new Date(end)
  return { date: localDate(s), from: localTime(s), to: localTime(e) }
}

/**
 * A local date and time as the form edits it ("2026-11-24T10:00", datetime-local) as an ISO instant
 * in UTC with its zone ("…Z") - the service reads a time without a zone as UTC, so a local time sent
 * as is would move by the offset. Null when it is malformed.
 */
export function localToIso(local: string): string | null {
  const date = new Date(local)
  return Number.isNaN(date.getTime()) ? null : date.toISOString()
}

/** The window as an ISO range for the API, or null when it is empty or malformed. */
export function toIsoRange(window: TimeWindow): { start: string; end: string } | null {
  const start = new Date(`${window.date}T${window.from}`)
  const end = new Date(`${window.date}T${window.to}`)
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime()) || end <= start) {
    return null
  }
  return { start: start.toISOString(), end: end.toISOString() }
}
