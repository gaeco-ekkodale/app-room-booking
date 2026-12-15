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
import { Building, Level, PlaceStatus, Room } from '../types'
import { UNBOOKABLE_CATEGORIES } from '../types'
import { BookingModal } from './BookingModal'
import { DeskPanel } from './DeskPanel'
import { categoryLabel } from '../utils/labels'
import { Origin, PanelHeader } from './PlacePanel'

interface Props {
  room: Room
  building: Building
  level: Level | null
  /** The map's window: the dialog's preset, and what the status says. */
  window?: { start: string; end: string } | null
  status?: PlaceStatus
  /** The status of a desk in the window, for the desks of an open-plan room. */
  deskStatus?: (deskId: string) => PlaceStatus | undefined
  onClose: () => void
}

const STATUS_TEXT: Record<PlaceStatus, string> = {
  free: 'Frei im gewählten Zeitraum',
  busy: 'Belegt im gewählten Zeitraum',
  mine: 'Von dir gebucht im gewählten Zeitraum',
}

const STATUS_TONE: Record<PlaceStatus, string> = {
  free: 'bg-green-50 text-green-800',
  busy: 'bg-red-50 text-red-800',
  mine: 'bg-blue-50 text-blue-800',
}

/** The room clicked on the map: what and where it is, whether it is free, and "Jetzt buchen". */
export function RoomPanel({ room, building, level, window, status, deskStatus, onClose }: Props) {
  const [showBooking, setShowBooking] = useState(false)

  const area = !UNBOOKABLE_CATEGORIES.has(room.category)
  const bookable = area && room.is_bookable

  if (room.is_open_plan) {
    return (
      <DeskPanel room={room} building={building} level={level} window={window} deskStatus={deskStatus} onClose={onClose} />
    )
  }

  return (
    <>
      <div className="flex flex-col h-full">
        <PanelHeader room={room} building={building} level={level} kind={categoryLabel(room.category)} onClose={onClose} />

        <div className="space-y-3 flex-1">
          {(room.area != null || !!room.capacity) && (
            <dl className="grid grid-cols-2 gap-2">
              {room.area != null && <Fact label="Fläche" value={`${room.area} m²`} />}
              {!!room.capacity && <Fact label="Personen" value={String(room.capacity)} />}
            </dl>
          )}
          {room.features && room.features.length > 0 && (
            <div className="flex flex-wrap gap-1">
              {room.features.map((f) => (
                <span key={f} className="bg-gray-100 text-gray-700 text-xs px-2 py-0.5 rounded-full">
                  {f}
                </span>
              ))}
            </div>
          )}
          {!area && <p className="text-sm text-gray-500">Flure, Treppen, Aufzüge und WCs sind nicht buchbar.</p>}
          {area && !room.is_bookable && (
            <p className="text-sm text-gray-500">
              Dieser Raum ist nicht zur Buchung freigegeben. Ein Administrator gibt Räume in der Raumbuchung unter
              „Verwaltung“ frei.
            </p>
          )}
          {bookable && status && <p className={`rounded-lg px-3 py-2 text-sm ${STATUS_TONE[status]}`}>{STATUS_TEXT[status]}</p>}
        </div>

        {bookable && (
          <button onClick={() => setShowBooking(true)} className="btn btn-primary mt-4 w-full">
            Jetzt buchen
          </button>
        )}
        <Origin nodeId={room.graph_node_id} globalId={room.global_id} />
      </div>

      {showBooking && (
        <BookingModal
          room={room}
          building={building}
          level={level}
          initialStart={window?.start}
          initialEnd={window?.end}
          origin={{ nodeId: room.graph_node_id, globalId: room.global_id }}
          onClose={() => setShowBooking(false)}
        />
      )}
    </>
  )
}

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg bg-gray-50 px-3 py-2">
      <dt className="text-xs text-gray-500">{label}</dt>
      <dd className="text-sm font-medium text-gray-900">{value}</dd>
    </div>
  )
}
