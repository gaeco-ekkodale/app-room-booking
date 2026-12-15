// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { useState, FormEvent } from 'react'
import { checkAvailability, createBooking } from '../api/bookings'
import { useQueryClient } from '@tanstack/react-query'
import { roomLabel } from '../utils/roomLabel'
import { Disclosure, Fields } from '../shared/components'
import { categoryLabel, formatWindow, levelLabel, placePath } from '../utils/labels'
import { isTaken, TAKEN, userMessage } from '../utils/messages'
import { localToIso } from '../utils/timeWindow'

/** The longest title the service accepts. */
export const TITLE_MAX = 255

/** Only what the dialog shows and books - the list, the map and the panels pass their own types. */
interface Named {
  id: string
  name: string
}

interface Props {
  /** The room booked, or the room the desk stands in - a desk on the storey has none. */
  room: (Named & { category?: string; long_name?: string | null }) | null
  building: { name: string }
  level: { name: string; short_name?: string | null; ordinal?: number | null } | null
  desk?: Named
  /** Preset window (ISO), e.g. the one chosen above the list; default: the next half hour. */
  initialStart?: string
  initialEnd?: string
  /** The graph node and IFC GlobalId of the place, where known (the map), for "Technische Details". */
  origin?: { nodeId?: string | null; globalId?: string | null }
  onClose: () => void
}

function toLocalDateTimeString(date: Date): string {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`
}

/**
 * Books one room or desk: where it is in the building, the window (preset from the list or the
 * map) and an optional title. Afterwards it says what was booked, where and when.
 */
export function BookingModal({ room, building, level, desk, initialStart, initialEnd, origin, onClose }: Props) {
  const qc = useQueryClient()
  const now = new Date()
  now.setMinutes(Math.ceil(now.getMinutes() / 30) * 30, 0, 0)
  const later = new Date(now.getTime() + 60 * 60 * 1000)
  if (initialStart && initialEnd) {
    now.setTime(new Date(initialStart).getTime())
    later.setTime(new Date(initialEnd).getTime())
  }

  const [start, setStart] = useState(toLocalDateTimeString(now))
  const [end, setEnd] = useState(toLocalDateTimeString(later))
  const [title, setTitle] = useState('')
  const [availability, setAvailability] = useState<boolean | null>(null)
  const [checking, setChecking] = useState(false)
  const [booking, setBooking] = useState(false)
  const [booked, setBooked] = useState<{ start: string; end: string } | null>(null)
  const [error, setError] = useState('')

  // What is booked: the desk if there is one, otherwise the room.
  const target = desk ? { desk_id: desk.id } : { room_id: room?.id }

  // Sent as UTC instants with their zone ("…Z"): the service reads a time without one as UTC.
  const isoWindow = () => {
    const from = localToIso(start)
    const to = localToIso(end)
    return from && to ? { start: from, end: to } : null
  }

  // List, map and viewer show who has what; after a booking - or a refused one - they ask again.
  const refreshViews = () =>
    Promise.all([
      qc.invalidateQueries({ queryKey: ['my-bookings'] }),
      qc.invalidateQueries({ queryKey: ['occupancy'] }),
      qc.invalidateQueries({ queryKey: ['bookings'] }),
      qc.invalidateQueries({ queryKey: ['space-by-node'] }),
    ])

  async function handleCheck() {
    setError('')
    setAvailability(null)
    const window = isoWindow()
    if (!window) return setError('Bitte Beginn und Ende angeben.')
    setChecking(true)
    try {
      const res = await checkAvailability({ ...target, start_time: window.start, end_time: window.end })
      setAvailability(res.available)
    } catch (err) {
      setError(userMessage(err, 'Die Verfügbarkeit konnte nicht geprüft werden.'))
    } finally {
      setChecking(false)
    }
  }

  async function handleBook(e: FormEvent) {
    e.preventDefault()
    setError('')
    const window = isoWindow()
    if (!window) return setError('Bitte Beginn und Ende angeben.')
    setBooking(true)
    try {
      await createBooking({ ...target, start_time: window.start, end_time: window.end, title: title || undefined })
      await refreshViews()
      setBooked(window)
    } catch (err) {
      // Someone else was quicker (the service or the database refused the overlap): say so in the
      // place of the availability check, and let list and map show the place as taken.
      if (isTaken(err)) setAvailability(false)
      else setError(userMessage(err, 'Die Buchung ist fehlgeschlagen. Bitte noch einmal versuchen.'))
      void refreshViews()
    } finally {
      setBooking(false)
    }
  }

  const roomText = roomLabel(room?.name, room?.long_name)
  const subject = desk ? desk.name : roomText
  const kind = desk ? 'Arbeitsplatz' : categoryLabel(room?.category)
  // Building › storey (› room, for a desk): the place's position in the building graph.
  const where = placePath(building.name, level ? levelLabel(level) : null, desk ? roomText : null)
  const input =
    'w-full border border-gray-300 rounded-lg px-2 py-1.5 text-sm focus:outline-hidden focus:ring-2 focus:ring-primary'

  return (
    <div className="fixed inset-0 bg-black/40 flex items-center justify-center z-50 p-4">
      <div role="dialog" aria-modal="true" aria-labelledby="booking-title" className="bg-white rounded-2xl shadow-xl w-full max-w-md">
        <div className="flex items-start justify-between p-6 border-b">
          <div className="min-w-0">
            <p className="text-xs text-gray-500 mb-0.5">{where}</p>
            <h2 id="booking-title" className="font-semibold text-gray-900">
              {subject}
            </h2>
            <p className="text-xs text-gray-500 mt-0.5">{kind}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Schließen"
            className="text-gray-400 hover:text-gray-600 text-xl leading-none ml-4"
          >
            ✕
          </button>
        </div>

        {booked ? (
          <div className="p-6 text-center" role="status">
            <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-green-100 text-2xl text-green-700">
              ✓
            </div>
            <p className="font-semibold text-green-800">Gebucht</p>
            <p className="mt-2 text-sm text-gray-800">
              {desk ? `Arbeitsplatz ${subject}` : subject}
              <br />
              <span className="text-gray-600">{formatWindow(booked.start, booked.end)}</span>
            </p>
            <p className="mt-1 text-xs text-gray-500">{where}</p>
            <p className="mt-3 text-sm text-gray-600">Die Buchung steht ab sofort unter „Meine Buchungen“.</p>
            <button onClick={onClose} className="btn btn-primary mt-4">
              Schließen
            </button>
          </div>
        ) : (
          <form onSubmit={handleBook} className="p-6 space-y-4">
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label htmlFor="booking-start" className="block text-xs font-medium text-gray-600 mb-1">
                  Von
                </label>
                <input
                  id="booking-start"
                  type="datetime-local"
                  value={start}
                  onChange={(e) => {
                    setStart(e.target.value)
                    setAvailability(null)
                  }}
                  className={input}
                  required
                />
              </div>
              <div>
                <label htmlFor="booking-end" className="block text-xs font-medium text-gray-600 mb-1">
                  Bis
                </label>
                <input
                  id="booking-end"
                  type="datetime-local"
                  value={end}
                  onChange={(e) => {
                    setEnd(e.target.value)
                    setAvailability(null)
                  }}
                  className={input}
                  required
                />
              </div>
            </div>

            <div>
              <label htmlFor="booking-title-input" className="block text-xs font-medium text-gray-600 mb-1">
                Titel (optional)
              </label>
              <input
                id="booking-title-input"
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="z. B. Team-Meeting"
                maxLength={TITLE_MAX}
                className={input}
              />
            </div>

            {availability === true && (
              <p className="text-sm text-green-700 bg-green-50 rounded-lg px-3 py-2">Frei in diesem Zeitraum.</p>
            )}
            {availability === false && (
              <p role="alert" className="text-sm text-red-700 bg-red-50 rounded-lg px-3 py-2">
                {TAKEN}
              </p>
            )}
            {error && <p className="text-sm text-red-600 bg-red-50 rounded-lg px-3 py-2">{error}</p>}

            <div className="flex gap-2 pt-2">
              <button type="button" onClick={handleCheck} disabled={checking} className="btn btn-outlined flex-1">
                {checking ? 'Prüfe…' : 'Verfügbarkeit prüfen'}
              </button>
              <button type="submit" disabled={booking || availability === false} className="btn btn-primary flex-1">
                {booking ? 'Buche…' : 'Buchen'}
              </button>
            </div>

            {(origin?.nodeId || origin?.globalId) && (
              <Disclosure summary="Technische Details">
                <Fields
                  rows={[
                    ['Knoten im Gebäudegraph', origin.nodeId],
                    ['IFC GlobalId', origin.globalId],
                  ]}
                />
              </Disclosure>
            )}
          </form>
        )}
      </div>
    </div>
  )
}
