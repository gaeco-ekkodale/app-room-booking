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
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { cancelBooking, createBooking } from '../api/bookings'
import { getSpaceByNode } from '../api/spaces'
import { notify } from '../features/progress/progressBoard'
import { ConfirmBar, ErrorNote, TimeWindowInputs } from '../shared/components'
import { TITLE_MAX } from './BookingModal'
import { bookingLink, navigationLink } from '../shared/routing'
import { formatWindow } from '../utils/labels'
import { technicalMessage, userMessage } from '../utils/messages'
import { spaceState, spaceTitle } from '../utils/spaceBooking'
import { defaultWindow, toIsoRange, type TimeWindow } from '../utils/timeWindow'

/**
 * Books the room or desk behind a graph node - the node viewer "Buchung" in other apps. Kept
 * small on purpose: where the place is, the host shows (e.g. IFClite next to it).
 */
export function SpaceBooking({ nodeId }: { nodeId: string }) {
  const [window, setWindow] = useState<TimeWindow>(() => defaultWindow())
  const [title, setTitle] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [working, setWorking] = useState(false)
  // Cancelling asks first, in place.
  const [confirming, setConfirming] = useState(false)
  const range = toIsoRange(window)
  const qc = useQueryClient()

  const { data: space, isLoading, error: loadError } = useQuery({
    queryKey: ['space-by-node', nodeId, range?.start, range?.end],
    queryFn: () => getSpaceByNode(nodeId, range),
  })

  async function run(action: () => Promise<unknown>, done: string, failed: string) {
    setError(null)
    setWorking(true)
    try {
      await action()
      notify({ severity: 'success', title: done })
    } catch (err) {
      setError(userMessage(err, failed))
    } finally {
      // Also after a refusal: someone else may have booked the place meanwhile (409), and the
      // status shown here should say so before the buttons work again.
      await Promise.all([
        qc.invalidateQueries({ queryKey: ['space-by-node', nodeId] }),
        qc.invalidateQueries({ queryKey: ['my-bookings'] }),
        qc.invalidateQueries({ queryKey: ['occupancy'] }),
      ])
      setWorking(false)
      setConfirming(false)
    }
  }

  if (isLoading) return <p className="p-4 text-sm text-gray-500">Buchungsdaten werden geladen…</p>
  if (loadError) {
    return (
      <ErrorNote
        text={userMessage(loadError, 'Die Raumbuchung ist gerade nicht erreichbar. Bitte gleich noch einmal versuchen.')}
        detail={technicalMessage(loadError)}
      />
    )
  }

  const state = spaceState(space ?? null, range)
  if (!space || state.kind === 'unknown') {
    return <p className="p-4 text-sm text-gray-500">{'message' in state ? state.message : ''}</p>
  }

  const { title: heading, location } = spaceTitle(space)
  const target = space.kind === 'desk' ? { desk_id: space.id } : { room_id: space.id }
  const link = 'text-sm text-primary hover:underline'
  const when = range ? formatWindow(range.start, range.end) : ''

  return (
    <div className="space-y-3 p-4 text-sm">
      <div>
        <h3 className="text-base font-semibold text-gray-900">{heading}</h3>
        {location && <p className="text-xs text-gray-500">{location}</p>}
        <p className="mt-1 text-xs text-gray-500">
          {space.kind === 'desk' ? 'Arbeitsplatz' : 'Raum'} aus dem gaeco-Gebäudegraph – hier direkt buchbar.
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <TimeWindowInputs value={window} onChange={setWindow} />
      </div>

      {state.kind === 'free' && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded-full bg-green-100 px-2 py-0.5 text-xs font-medium text-green-800">Frei</span>
          <input
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Titel (optional)"
            aria-label="Titel"
            maxLength={TITLE_MAX}
            className="min-w-40 flex-1 rounded-lg border border-gray-300 px-2 py-1.5"
          />
          <button
            disabled={working || !range}
            onClick={() =>
              run(
                () => createBooking({ ...target, start_time: range!.start, end_time: range!.end, title: title || undefined }),
                `Gebucht: ${heading}, ${when}`,
                'Die Buchung ist fehlgeschlagen. Bitte noch einmal versuchen.',
              )
            }
            className="btn btn-primary"
          >
            Buchen
          </button>
        </div>
      )}
      {state.kind === 'mine' && !confirming && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded-full bg-primary/10 px-2 py-0.5 text-xs font-medium text-primary">
            Von dir gebucht
          </span>
          <button disabled={working} onClick={() => setConfirming(true)} className="btn btn-danger">
            Stornieren
          </button>
        </div>
      )}
      {state.kind === 'mine' && confirming && (
        <ConfirmBar
          text={`Buchung ${heading}${when ? `, ${when}` : ''} stornieren?`}
          action="Stornieren"
          busyLabel="Wird storniert…"
          busy={working}
          onConfirm={() =>
            void run(
              () => cancelBooking(state.bookingId),
              `Buchung storniert – ${heading} ist wieder frei.`,
              'Die Buchung konnte nicht storniert werden.',
            )
          }
          onCancel={() => setConfirming(false)}
        />
      )}
      {state.kind === 'busy' && (
        <p>
          <span className="rounded-full bg-red-100 px-2 py-0.5 text-xs font-medium text-red-800">Belegt</span>{' '}
          <span className="text-gray-600">{state.message}</span>
        </p>
      )}
      {(state.kind === 'refused' || state.kind === 'window') && <p className="text-gray-600">{state.message}</p>}
      {error && <p className="text-red-600">{error}</p>}

      {space.building_id && (
        <div className="flex gap-4 border-t border-gray-100 pt-2">
          <a href={bookingLink({ buildingId: space.building_id, window })} className={link}>
            In Raumbuchung öffnen
          </a>
          <a
            href={navigationLink({
              buildingId: space.building_id,
              ...(space.kind === 'desk' ? { deskId: space.id } : { roomId: space.id }),
              window,
            })}
            className={link}
          >
            Auf Karte zeigen
          </a>
        </div>
      )}
    </div>
  )
}
