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
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { cancelBooking, createBookings } from '../api/bookings'
import { ApiError } from '../api/client'
import { getOccupancy } from '../api/occupancy'
import { notify } from '../features/progress/progressBoard'
import { navigationLink } from '../shared/routing'
import { EmptyState, ErrorNote, Facts, Intro } from '../shared/components'
import { count, formatWindow, levelLabel, occupancyFacts, placesTaken } from '../utils/labels'
import { isTaken, shortReason, TAKEN_SHORT, technicalMessage, userMessage } from '../utils/messages'
import { fromIsoRange } from '../utils/timeWindow'
import { DeskOccupancy, LevelOccupancy, RoomOccupancy } from '../types'
import { BookingModal } from './BookingModal'

interface Props {
  buildingId: string
  start: string
  end: string
}

type Target = { room_id: string } | { desk_id: string }

/** The place whose booking dialog is open. */
type Dialog = {
  level: LevelOccupancy
  room: RoomOccupancy | null
  desk: DeskOccupancy | null
}

const keyOf = (t: Target) => ('room_id' in t ? `room:${t.room_id}` : `desk:${t.desk_id}`)

/**
 * Rooms and desks of one building for one time window, storey by storey - booking without a
 * floor plan. Open-plan rooms are booked per desk; desks that hang on a storey without a room are
 * listed under the storey. Above the list: what it is, where the places come from (the gaeco
 * building graph) and the key numbers of the window.
 */
export function OccupancyView({ buildingId, start, end }: Props) {
  const qc = useQueryClient()
  const [onlyFree, setOnlyFree] = useState(false)
  const [search, setSearch] = useState('')
  // Places picked for one booking of several (PBI 9746), by key "room:<id>" / "desk:<id>".
  const [selected, setSelected] = useState<Map<string, Target>>(new Map())
  // A new building or window starts without picked places (reset during render, not in an effect).
  const windowKey = `${buildingId}|${start}|${end}`
  const [selectedFor, setSelectedFor] = useState(windowKey)
  if (selectedFor !== windowKey) {
    setSelectedFor(windowKey)
    setSelected(new Map())
  }
  const [dialog, setDialog] = useState<Dialog | null>(null)
  // Storeys folded away by the user, by level id.
  const [folded, setFolded] = useState<Set<string>>(new Set())
  const fold = (levelId: string) =>
    setFolded((current) => {
      const next = new Set(current)
      if (next.has(levelId)) next.delete(levelId)
      else next.add(levelId)
      return next
    })

  const { data, isLoading, error } = useQuery({
    queryKey: ['occupancy', buildingId, start, end],
    queryFn: () => getOccupancy(buildingId, start, end),
  })

  const refresh = () =>
    Promise.all([
      qc.invalidateQueries({ queryKey: ['occupancy', buildingId] }),
      qc.invalidateQueries({ queryKey: ['my-bookings'] }),
    ])

  const cancel = useMutation({
    mutationFn: ({ bookingId }: { bookingId: string; name: string }) => cancelBooking(bookingId),
    onSuccess: (_, { name }) =>
      notify({ severity: 'success', title: name ? `Buchung storniert – ${name} ist wieder frei.` : 'Buchung storniert.' }),
    onError: (e: Error) =>
      notify({ severity: 'error', title: userMessage(e, 'Die Buchung konnte nicht storniert werden.') }),
    onSettled: refresh,
  })
  const bookSelected = useMutation({
    mutationFn: (targets: Target[]) => createBookings(targets, start, end),
    onSuccess: (bookings, targets) => {
      setSelected(new Map())
      const names = targets.map((t) => nameOf('room_id' in t ? t.room_id : t.desk_id)).filter(Boolean)
      notify({
        severity: 'success',
        title: `${count(bookings.length, 'Platz', 'Plätze')} gebucht`,
        detail: [names.join(', '), formatWindow(start, end), 'Zu finden unter „Meine Buchungen“.']
          .filter(Boolean)
          .join(' · '),
      })
    },
    onError: async (e: Error, targets) => {
      const conflicts =
        e instanceof ApiError
          ? ((e.detail as { conflicts?: { room_id?: string; desk_id?: string; reason: string }[] })
              ?.conflicts ?? [])
          : []
      // The places that failed, with their reason: "Tisch 3 (schon gebucht)".
      const failed = conflicts
        .filter((c) => c.room_id || c.desk_id)
        .map((c) => ({
          key: c.room_id ? `room:${c.room_id}` : `desk:${c.desk_id}`,
          name: nameOf(c.room_id ?? c.desk_id ?? ''),
          why: shortReason(c.reason),
        }))
      if (failed.length === 0 && isTaken(e)) {
        // The database refused an overlap the service's check missed (booked elsewhere at the same
        // moment). It does not say which place - the fresh list does.
        const fresh = await qc
          .fetchQuery({
            queryKey: ['occupancy', buildingId, start, end],
            queryFn: () => getOccupancy(buildingId, start, end),
            staleTime: 0,
          })
          .catch(() => null)
        if (fresh) failed.push(...placesTaken(fresh, targets.map(keyOf)).map((p) => ({ ...p, why: TAKEN_SHORT })))
      }
      // The places that failed are taken out of the selection; the rest can be booked again.
      setSelected((current) => {
        const next = new Map(current)
        failed.forEach((f) => next.delete(f.key))
        return next
      })
      const named = failed.filter((f) => f.name).map((f) => (f.why ? `${f.name} (${f.why})` : f.name))
      notify({
        severity: 'error',
        title: 'Nichts gebucht',
        detail: named.length
          ? `Nicht verfügbar: ${named.join(', ')}. Diese Plätze sind aus der Auswahl genommen – die übrigen erneut buchen.`
          : userMessage(e, 'Die Plätze konnten nicht gebucht werden.'),
      })
    },
    onSettled: refresh,
  })
  const busy = cancel.isPending || bookSelected.isPending

  const toggle = (target: Target) =>
    setSelected((current) => {
      const next = new Map(current)
      const key = keyOf(target)
      if (next.has(key)) next.delete(key)
      else next.set(key, target)
      return next
    })
  const isSelected = (target: Target) => selected.has(keyOf(target))

  function nameOf(id: string): string {
    for (const level of data?.levels ?? []) {
      for (const room of level.rooms) {
        if (room.id === id) return room.name
        const desk = room.desks.find((d) => d.id === id)
        if (desk) return desk.name
      }
      const desk = level.desks.find((d) => d.id === id)
      if (desk) return desk.name
    }
    return ''
  }

  if (isLoading) return <Hint text="Räume und Arbeitsplätze werden geladen…" />
  if (error) {
    return (
      <ErrorNote
        text={userMessage(error, 'Die Verfügbarkeit konnte nicht geladen werden. Bitte gleich noch einmal versuchen.')}
        detail={technicalMessage(error)}
      />
    )
  }
  if (!data) return null

  const term = search.trim().toLowerCase()
  const matches = (name: string, longName?: string | null) =>
    !term || name.toLowerCase().includes(term) || (longName ?? '').toLowerCase().includes(term)
  const showDesk = (d: DeskOccupancy, room?: RoomOccupancy) =>
    (!onlyFree || d.free) && (matches(d.name) || (room ? matches(room.name, room.long_name) : false))
  const showRoom = (r: RoomOccupancy) =>
    r.is_open_plan
      ? r.desks.some((d) => showDesk(d, r)) || (!onlyFree && matches(r.name, r.long_name))
      : (!onlyFree || r.free) && matches(r.name, r.long_name)

  const levels = data.levels
    .map((level) => ({
      level,
      rooms: level.rooms.filter(showRoom),
      desks: level.desks.filter((d) => showDesk(d)),
    }))
    .filter((l) => l.rooms.length > 0 || l.desks.length > 0)

  // A selected place that got taken meanwhile keeps its checkbox, so it can be unticked.
  const pick = (free: boolean, target: Target) =>
    free || isSelected(target) ? (
      <input
        type="checkbox"
        aria-label="Für Sammelbuchung auswählen"
        checked={isSelected(target)}
        disabled={busy}
        onChange={() => toggle(target)}
      />
    ) : null

  // Opens the booking dialog for a place, with the window chosen above as its preset.
  const openDialog = (target: Target) => {
    for (const level of data.levels) {
      for (const room of level.rooms) {
        if ('room_id' in target && room.id === target.room_id) return setDialog({ level, room, desk: null })
        const desk = room.desks.find((d) => 'desk_id' in target && d.id === target.desk_id)
        if (desk) return setDialog({ level, room, desk })
      }
      const desk = level.desks.find((d) => 'desk_id' in target && d.id === target.desk_id)
      if (desk) return setDialog({ level, room: null, desk })
    }
  }

  const actions = (free: boolean, myBookingId: string | null, target: Target) => {
    if (myBookingId) {
      const name = nameOf('room_id' in target ? target.room_id : target.desk_id)
      return (
        <button
          disabled={busy}
          onClick={() => cancel.mutate({ bookingId: myBookingId, name })}
          className="text-xs text-red-600 hover:text-red-800 disabled:opacity-50"
        >
          Stornieren
        </button>
      )
    }
    if (!free) return null
    return (
      <button
        disabled={busy}
        onClick={() => openDialog(target)}
        className="btn btn-primary btn-small"
      >
        Buchen
      </button>
    )
  }

  const facts = occupancyFacts(data)
  // Nothing released: the starting point of every building, explained instead of an empty list.
  const nothingReleased = data.levels.every((l) => l.rooms.length === 0 && l.desks.length === 0)

  return (
    <div className="flex-1 overflow-auto px-4 py-5 sm:px-6">
      <Intro>
        Räume und Arbeitsplätze von <strong className="font-medium text-gray-800">{data.building_name}</strong> –
        direkt aus dem gaeco-Gebäudegraph, Geschoss für Geschoss. Die Raumbuchung führt keine eigene Raumliste: Sie
        zeigt, was im gewählten Zeitraum frei ist, und bucht es. In Großräumen wird ein einzelner Arbeitsplatz gebucht.
      </Intro>

      {nothingReleased ? (
        <EmptyState title="In diesem Gebäude ist noch nichts zur Buchung freigegeben.">
          Die Räume und Arbeitsplätze sind im Gebäudegraph vorhanden. Ein Administrator gibt sie im Reiter
          „Verwaltung“ frei – erst dann erscheinen sie hier.
        </EmptyState>
      ) : (
        <Facts
          items={[
            ['Geschosse', facts.levels],
            ['Buchbare Räume', facts.rooms],
            ['Arbeitsplätze', facts.desks],
            ['Frei im Zeitraum', facts.free],
            ...(facts.mine > 0 ? ([['Von dir gebucht', facts.mine]] as [string, number][]) : []),
          ]}
        />
      )}

      <div className={`mb-4 flex flex-wrap items-center gap-4 ${nothingReleased ? 'hidden' : ''}`}>
        <input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Raum oder Arbeitsplatz suchen…"
          aria-label="Raum oder Arbeitsplatz suchen"
          className="w-full rounded-lg border border-gray-300 px-3 py-1.5 text-sm sm:w-64"
        />
        <label className="flex items-center gap-2 text-sm text-gray-700">
          <input type="checkbox" checked={onlyFree} onChange={(e) => setOnlyFree(e.target.checked)} />
          Nur freie anzeigen
        </label>
        {selected.size > 0 && (
          <span className="flex flex-wrap items-center gap-2 rounded-lg bg-primary/5 px-3 py-1 text-sm text-primary">
            {selected.size} ausgewählt
            <button
              disabled={busy}
              onClick={() => bookSelected.mutate([...selected.values()])}
              className="btn btn-primary btn-small"
            >
              Ausgewählte buchen
            </button>
            <button onClick={() => setSelected(new Map())} className="text-xs text-primary hover:underline">
              Auswahl aufheben
            </button>
          </span>
        )}
      </div>

      {!nothingReleased && levels.length === 0 && (
        <Hint
          text={
            term
              ? `Kein Raum und kein Arbeitsplatz passt zu „${search.trim()}“.`
              : 'Im gewählten Zeitraum ist nichts frei – einen anderen Zeitraum wählen oder „Nur freie anzeigen“ ausschalten.'
          }
        />
      )}

      {levels.map(({ level, rooms, desks }) => (
        <LevelSection
          key={level.id}
          level={level}
          places={rooms.length + desks.length}
          folded={folded.has(level.id)}
          onFold={() => fold(level.id)}
        >
          {rooms.map((room) => (
            <RoomRows
              key={room.id}
              room={room}
              desks={room.desks.filter((d) => showDesk(d, room))}
              mapLink={
                data.has_geometry && room.has_geometry
                  ? navigationLink({
                      buildingId: data.building_id,
                      roomId: room.id,
                      window: fromIsoRange(start, end),
                    })
                  : null
              }
              actions={actions}
              pick={pick}
            />
          ))}
          {desks.length > 0 && (
            <>
              <tr className="bg-gray-50">
                <td colSpan={5} className="px-3 py-1.5 text-xs font-medium text-gray-500">
                  Arbeitsplätze ohne Raumzuordnung
                </td>
              </tr>
              {desks.map((desk) => (
                <DeskRow key={desk.id} desk={desk} actions={actions} pick={pick} />
              ))}
            </>
          )}
        </LevelSection>
      ))}

      {dialog && (
        <BookingModal
          room={dialog.room}
          desk={dialog.desk ?? undefined}
          building={{ name: data.building_name }}
          level={dialog.level}
          initialStart={start}
          initialEnd={end}
          onClose={() => {
            setDialog(null)
            void refresh()
          }}
        />
      )}
    </div>
  )
}

function LevelSection({
  level,
  places,
  folded,
  onFold,
  children,
}: {
  level: LevelOccupancy
  places: number
  folded: boolean
  onFold: () => void
  children: React.ReactNode
}) {
  return (
    <section className="mb-6">
      <h3 className="mb-2 text-sm font-semibold text-gray-800">
        <button
          onClick={onFold}
          aria-expanded={!folded}
          className="flex items-center gap-2 hover:text-primary"
        >
          <span className="w-3 text-xs text-gray-500">{folded ? '▸' : '▾'}</span>
          {levelLabel(level)}
          {folded && <span className="text-xs font-normal text-gray-400">{places} Einträge</span>}
        </button>
      </h3>
      {!folded && (
        // Narrow screens scroll the table sideways instead of squeezing the columns.
        <div className="overflow-x-auto rounded-lg shadow-xs">
          <table className="w-full min-w-[36rem] bg-white text-sm">
            <thead className="bg-gray-50 text-left text-xs text-gray-500">
              <tr>
                <th className="w-8 px-3 py-2">
                  <span className="sr-only">Für Sammelbuchung auswählen</span>
                </th>
                <th className="px-3 py-2 font-medium">Raum / Arbeitsplatz</th>
                <th className="w-28 px-3 py-2 font-medium">Fläche</th>
                <th className="w-44 px-3 py-2 font-medium">Status im Zeitraum</th>
                <th className="w-40 px-3 py-2">
                  <span className="sr-only">Aktion</span>
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">{children}</tbody>
          </table>
        </div>
      )}
    </section>
  )
}

type Actions = (free: boolean, myBookingId: string | null, target: Target) => React.ReactNode
type Pick = (free: boolean, target: Target) => React.ReactNode

function Status({ free, mine }: { free: boolean; mine: boolean }) {
  if (mine) return <span className="text-primary">Von dir gebucht</span>
  return free ? <span className="text-green-700">Frei</span> : <span className="text-gray-500">Belegt</span>
}

function RoomRows({
  room,
  desks,
  mapLink,
  actions,
  pick,
}: {
  room: RoomOccupancy
  desks: DeskOccupancy[]
  mapLink: string | null
  actions: Actions
  pick: Pick
}) {
  const freeDesks = room.desks.filter((d) => d.free).length
  return (
    <>
      <tr>
        <td className="px-3 py-2">
          {!room.is_open_plan && !room.my_booking_id && pick(room.free, { room_id: room.id })}
        </td>
        <td className="px-3 py-2">
          <span className="font-medium text-gray-900">{room.name}</span>
          {room.long_name && <span className="ml-2 text-gray-500">{room.long_name}</span>}
          {room.is_open_plan && (
            <span
              title="Hier werden einzelne Arbeitsplätze gebucht, nicht der ganze Raum."
              className="ml-2 rounded-sm bg-amber-100 px-1.5 py-0.5 text-xs text-amber-800"
            >
              Großraum
            </span>
          )}
          {mapLink && (
            <Link to={mapLink} className="ml-3 text-xs text-primary hover:underline">
              Auf Karte zeigen
            </Link>
          )}
        </td>
        <td className="px-3 py-2 text-gray-600">{room.area != null ? `${room.area} m²` : '—'}</td>
        <td className="px-3 py-2">
          {room.is_open_plan ? (
            <span className="text-gray-600">
              {freeDesks} von {count(room.desks.length, 'Arbeitsplatz', 'Arbeitsplätzen')} frei
            </span>
          ) : (
            <Status free={room.free} mine={!!room.my_booking_id} />
          )}
        </td>
        <td className="px-3 py-2 text-right">
          {!room.is_open_plan && actions(room.free, room.my_booking_id, { room_id: room.id })}
        </td>
      </tr>
      {desks.map((desk) => (
        <DeskRow key={desk.id} desk={desk} actions={actions} pick={pick} indent />
      ))}
    </>
  )
}

function DeskRow({
  desk,
  actions,
  pick,
  indent,
}: {
  desk: DeskOccupancy
  actions: Actions
  pick: Pick
  indent?: boolean
}) {
  return (
    <tr>
      <td className="px-3 py-1.5">{!desk.my_booking_id && pick(desk.free, { desk_id: desk.id })}</td>
      <td className={`py-1.5 pr-3 text-gray-800 ${indent ? 'pl-8' : 'pl-3'}`}>{desk.name}</td>
      <td className="px-3 py-1.5" />
      <td className="px-3 py-1.5">
        <Status free={desk.free} mine={!!desk.my_booking_id} />
      </td>
      <td className="px-3 py-1.5 text-right">
        {actions(desk.free, desk.my_booking_id, { desk_id: desk.id })}
      </td>
    </tr>
  )
}

function Hint({ text }: { text: string }) {
  return <div className="flex flex-1 items-center justify-center p-8 text-sm text-gray-400">{text}</div>
}
