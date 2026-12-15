// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { TimeWindow } from '../utils/timeWindow'

// Mount routes of the two menu entries. Both containers know both (see env.d.ts), so one app can
// link into the other - the host's router handles the absolute path.

function normalize(path: string | undefined, fallback: string): string {
  const trimmed = (path ?? '').trim().replace(/^\/+|\/+$/g, '')
  return `/${trimmed || fallback}`
}

export const bookingPath = () => normalize(import.meta.env.VITE_BOOKING_PATH, 'room-booking')
export const navigationPath = () =>
  normalize(import.meta.env.VITE_NAVIGATION_PATH, 'room-navigation')

/** Link into the navigation app, optionally preselecting a building, a target room and the
 *  time window the map shows (so it is coloured like the list the link came from). */
export function navigationLink(
  target: { buildingId?: string; roomId?: string; deskId?: string; window?: TimeWindow } = {},
): string {
  const query = new URLSearchParams()
  if (target.buildingId) query.set('building', target.buildingId)
  if (target.roomId) query.set('room', target.roomId)
  if (target.deskId) query.set('desk', target.deskId)
  setWindow(query, target.window)
  return withQuery(navigationPath(), query)
}

/** Link into the booking app: a building, a tab (availability or my bookings) and a window. */
export function bookingLink(
  target: { buildingId?: string; tab?: 'availability' | 'mine'; window?: TimeWindow } = {},
): string {
  const query = new URLSearchParams()
  if (target.buildingId) query.set('building', target.buildingId)
  if (target.tab) query.set('tab', target.tab)
  setWindow(query, target.window)
  return withQuery(bookingPath(), query)
}

/** The window a link brings along (?date=&from=&to=), if complete. */
export function windowFromQuery(params: URLSearchParams): TimeWindow | null {
  const [date, from, to] = [params.get('date'), params.get('from'), params.get('to')]
  return date && from && to ? { date, from, to } : null
}

function setWindow(query: URLSearchParams, window?: TimeWindow) {
  if (!window) return
  query.set('date', window.date)
  query.set('from', window.from)
  query.set('to', window.to)
}

function withQuery(path: string, query: URLSearchParams): string {
  const search = query.toString()
  return search ? `${path}?${search}` : path
}
