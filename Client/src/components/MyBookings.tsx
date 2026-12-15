// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { useQuery, useQueryClient } from '@tanstack/react-query'
import { getMyBookings, cancelBooking } from '../api/bookings'
import { Booking } from '../types'
import { roomLabel } from '../utils/roomLabel'

function formatDateTime(iso: string): string {
  return new Date(iso).toLocaleString('de-DE', {
    day: '2-digit', month: '2-digit', year: 'numeric',
    hour: '2-digit', minute: '2-digit',
  })
}

export function MyBookings() {
  const qc = useQueryClient()
  const { data: bookings = [], isLoading } = useQuery({
    queryKey: ['my-bookings'],
    queryFn: getMyBookings,
  })

  async function handleCancel(booking: Booking) {
    if (!confirm('Buchung wirklich stornieren?')) return
    await cancelBooking(booking.id)
    await qc.invalidateQueries({ queryKey: ['my-bookings'] })
  }

  const active = bookings.filter((b) => b.status === 'confirmed')
  const past = bookings.filter((b) => b.status === 'cancelled')

  return (
    <div className="h-full overflow-y-auto px-6 py-5">
      <h2 className="text-lg font-semibold text-gray-900 mb-4">Meine Buchungen</h2>

      {isLoading && <p className="text-sm text-gray-500">Lade…</p>}

      {active.length === 0 && !isLoading && (
        <p className="text-sm text-gray-400 italic mb-6">Keine aktiven Buchungen.</p>
      )}

      <div className="space-y-3 mb-8">
        {active.map((b) => (
          <BookingCard key={b.id} booking={b} onCancel={() => handleCancel(b)} />
        ))}
      </div>

      {past.length > 0 && (
        <>
          <h3 className="text-sm font-medium text-gray-500 uppercase tracking-wide mb-2">Storniert</h3>
          <div className="space-y-2">
            {past.map((b) => (
              <BookingCard key={b.id} booking={b} cancelled />
            ))}
          </div>
        </>
      )}
    </div>
  )
}

function BookingCard({
  booking, onCancel, cancelled,
}: {
  booking: Booking
  onCancel?: () => void
  cancelled?: boolean
}) {
  const subject = booking.desk_name
    ? `${booking.desk_name} (${roomLabel(booking.room_name, booking.room_long_name) || 'Tisch'})`
    : (roomLabel(booking.room_name, booking.room_long_name) || (booking.room_id ? 'Raumbuchung' : 'Tischbuchung'))

  const location = [booking.building_name, booking.level_name].filter(Boolean).join(' · ')

  return (
    <div className={`border rounded-xl p-4 ${cancelled ? 'border-gray-200 opacity-60' : 'border-gray-200 hover:border-primary/30'}`}>
      <div className="flex items-start justify-between gap-2">
        <div className="flex-1 min-w-0">
          {location && (
            <p className="text-xs text-gray-400 mb-0.5 truncate">{location}</p>
          )}
          <p className="font-medium text-sm text-gray-900 truncate">
            {booking.title ?? subject}
          </p>
          {booking.title && (
            <p className="text-xs text-gray-500 truncate">{subject}</p>
          )}
          <p className="text-xs text-gray-500 mt-0.5">
            {formatDateTime(booking.start_time)} – {formatDateTime(booking.end_time)}
          </p>
        </div>
        {!cancelled && (
          <button
            onClick={onCancel}
            className="text-xs text-red-500 hover:text-red-700 whitespace-nowrap"
          >
            Stornieren
          </button>
        )}
      </div>
    </div>
  )
}
