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
import { useQuery } from '@tanstack/react-query'
import { Building, Desk, Level, PlaceStatus, Room } from '../types'
import { getDesks } from '../api/desks'
import { BookingModal } from './BookingModal'
import { Origin, PanelHeader } from './PlacePanel'

interface Props {
  room: Room
  building: Building
  level: Level | null
  /** The map's window - the dialog's preset. */
  window?: { start: string; end: string } | null
  /** The status of a desk in the window (from the occupancy the map is coloured with). */
  deskStatus?: (deskId: string) => PlaceStatus | undefined
  onClose: () => void
}

const STATUS: Record<PlaceStatus, { text: string; tone: string }> = {
  free: { text: 'Frei', tone: 'bg-green-100 text-green-800' },
  busy: { text: 'Belegt', tone: 'bg-red-100 text-red-800' },
  mine: { text: 'Von dir gebucht', tone: 'bg-blue-100 text-blue-800' },
}

/** An open-plan room clicked on the map: its bookable desks with their status in the window. */
export function DeskPanel({ room, building, level, window, deskStatus, onClose }: Props) {
  const [selectedDesk, setSelectedDesk] = useState<Desk | null>(null)

  const { data: desks, isLoading, error } = useQuery({
    queryKey: ['desks', room.id],
    queryFn: () => getDesks(room.id),
    // Only desks an admin released (or the name pattern makes desks) can be booked.
    select: (all) => all.filter((desk) => desk.is_bookable),
  })

  return (
    <>
      <div className="flex flex-col h-full">
        <PanelHeader room={room} building={building} level={level} kind="Großraum" onClose={onClose} />
        <p className="mb-3 text-sm text-gray-600">
          Hier wird ein einzelner Arbeitsplatz gebucht. Freie Arbeitsplätze sind auf dem Grundriss grün.
        </p>

        {isLoading && <p className="text-sm text-gray-500">Arbeitsplätze werden geladen…</p>}
        {error && <p className="text-sm text-red-600">Die Arbeitsplätze konnten nicht geladen werden.</p>}

        {desks && desks.length === 0 && (
          <p className="text-sm text-gray-500">
            In diesem Großraum ist noch kein Arbeitsplatz zur Buchung freigegeben.
          </p>
        )}

        <div className="flex-1 overflow-y-auto space-y-2">
          {desks?.map((desk) => {
            const status = window ? deskStatus?.(desk.id) : undefined
            const busy = status === 'busy'
            return (
              <button
                key={desk.id}
                onClick={() => setSelectedDesk(desk)}
                disabled={busy}
                className="w-full text-left border border-gray-200 rounded-xl px-4 py-3 hover:border-primary/60 hover:bg-primary/5 transition-colors disabled:cursor-default disabled:opacity-60 disabled:hover:border-gray-200 disabled:hover:bg-transparent"
              >
                <span className="flex items-center justify-between gap-2">
                  <span className="font-medium text-sm text-gray-900">{desk.name}</span>
                  {status && (
                    <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${STATUS[status].tone}`}>
                      {STATUS[status].text}
                    </span>
                  )}
                </span>
                {desk.features && desk.features.length > 0 && (
                  <span className="mt-0.5 block text-xs text-gray-500">{desk.features.join(' · ')}</span>
                )}
              </button>
            )
          })}
        </div>
        <Origin nodeId={room.graph_node_id} globalId={room.global_id} />
      </div>

      {selectedDesk && (
        <BookingModal
          room={room}
          building={building}
          level={level}
          desk={selectedDesk}
          initialStart={window?.start}
          initialEnd={window?.end}
          origin={{ nodeId: selectedDesk.graph_node_id, globalId: selectedDesk.global_id }}
          onClose={() => setSelectedDesk(null)}
        />
      )}
    </>
  )
}
