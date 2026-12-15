// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { useState } from 'react'
import { Booking } from '../types'
import { bookingSubject, formatWindow } from '../utils/labels'

interface Props {
  bookings: Booking[]
  onJumpToRoom: (booking: Booking) => void
  /** The bin next to a booking. */
  onCancel?: (booking: Booking) => void
  /** Right click on a booking (e.g. a menu to cancel it). */
  onContextMenu?: (booking: Booking, x: number, y: number) => void
}

/** My upcoming bookings in the building shown, the next one first; a click jumps to the place. */
export function BuildingBookingsPanel({ bookings, onJumpToRoom, onCancel, onContextMenu }: Props) {
  const [open, setOpen] = useState(true)

  const now = new Date()
  const active = bookings
    .filter((b) => b.status === 'confirmed' && new Date(b.end_time) > now)
    .sort((a, b) => a.start_time.localeCompare(b.start_time))

  return (
    <div className="border-t border-gray-200 mt-2 pt-2">
      <button
        onClick={() => setOpen((v) => !v)}
        className="w-full flex items-center justify-between text-xs font-semibold text-gray-500 uppercase tracking-wide px-1 mb-1 hover:text-gray-700"
      >
        <span>Meine Buchungen</span>
        <span className="text-gray-400">{open ? '▲' : '▼'}</span>
      </button>

      {open && (
        <div className="flex flex-col gap-1 max-h-64 overflow-y-auto">
          {active.length === 0 && (
            <p className="text-xs text-gray-500 italic px-1">
              Noch keine Buchung in diesem Gebäude. Grüne Plätze auf dem Grundriss anklicken, um zu buchen.
            </p>
          )}
          {active.map((b) => {
            const subject = bookingSubject(b)
            return (
              <div key={b.id} className="group relative">
                <button
                  onClick={() => onJumpToRoom(b)}
                  onContextMenu={(e) => {
                    if (!onContextMenu) return
                    e.preventDefault()
                    onContextMenu(b, e.clientX, e.clientY)
                  }}
                  className="w-full text-left pl-2 pr-7 py-1.5 rounded-lg hover:bg-primary/5 hover:text-primary transition-colors"
                  title="Zum Platz springen – Rechtsklick: stornieren"
                >
                  <p className="text-xs font-medium text-gray-800 group-hover:text-primary truncate">
                    {b.title ? b.title : subject}
                  </p>
                  {b.title && (
                    <p className="text-xs text-gray-500 truncate">{subject}</p>
                  )}
                  <p className="text-xs text-gray-500 truncate">{formatWindow(b.start_time, b.end_time)}</p>
                </button>
                {onCancel && new Date(b.end_time) > new Date() && (
                  <button
                    onClick={() => onCancel(b)}
                    title="Buchung stornieren"
                    aria-label="Buchung stornieren"
                    className="absolute right-1 top-1.5 rounded p-1 text-gray-400 opacity-0 transition-opacity hover:bg-red-50 hover:text-red-600 focus:opacity-100 group-hover:opacity-100"
                  >
                    <svg viewBox="0 0 20 20" fill="currentColor" className="h-4 w-4" aria-hidden="true">
                      <path
                        fillRule="evenodd"
                        d="M8.75 1A2.75 2.75 0 006 3.75v.443c-.795.077-1.584.176-2.365.298a.75.75 0 10.23 1.482l.149-.022.841 10.518A2.75 2.75 0 007.596 19h4.807a2.75 2.75 0 002.742-2.53l.841-10.52.149.023a.75.75 0 00.23-1.482A41.03 41.03 0 0014 4.193V3.75A2.75 2.75 0 0011.25 1h-2.5zM10 4c.84 0 1.673.025 2.5.075V3.75c0-.69-.56-1.25-1.25-1.25h-2.5c-.69 0-1.25.56-1.25 1.25v.325C8.327 4.025 9.16 4 10 4zM8.58 7.72a.75.75 0 00-1.5.06l.3 7.5a.75.75 0 101.5-.06l-.3-7.5zm4.34.06a.75.75 0 10-1.5-.06l-.3 7.5a.75.75 0 101.5.06l.3-7.5z"
                        clipRule="evenodd"
                      />
                    </svg>
                  </button>
                )}
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
