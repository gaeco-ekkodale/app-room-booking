// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { ReactNode, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  getBuildingSettings,
  updateBuildingSettings,
  updateFurnitureSetting,
  updateLevelSetting,
  updateRoomSetting,
  updateSelection,
} from '../api/admin'
import { BuildingSettings, Choice, FurnitureSetting, LevelSetting, RoomSetting } from '../types'
import { ErrorNote, Intro } from '../shared/components'
import { technicalMessage, userMessage } from '../utils/messages'

/** A selected row: a room or a piece of furniture. */
type Key = `room:${string}` | `furniture:${string}`
const roomKey = (id: string): Key => `room:${id}`
const furnitureKey = (id: string): Key => `furniture:${id}`

/**
 * Admin settings of one building. Nothing is bookable until it is released: per room, per storey,
 * or for the whole building ("release rooms automatically"). Desks in a released room follow the
 * name pattern unless set individually. "Auto" follows the building settings at the top; every
 * choice survives the next update from the gaeco graph. Rooms and furniture can be selected and
 * changed together.
 */
export function AdminView({ buildingId }: { buildingId: string }) {
  const qc = useQueryClient()
  const [error, setError] = useState<string | null>(null)
  const [selected, setSelected] = useState<Set<Key>>(new Set())
  const key = ['admin-settings', buildingId]
  const { data, isLoading, error: loadError } = useQuery({
    queryKey: key,
    queryFn: () => getBuildingSettings(buildingId),
  })

  const save = useMutation({
    mutationFn: (change: () => Promise<BuildingSettings>) => change(),
    onSuccess: (settings) => {
      setError(null)
      qc.setQueryData(key, settings)
      // What users see changes with it: the availability, and the notes on their bookings.
      void qc.invalidateQueries({ queryKey: ['occupancy', buildingId] })
      void qc.invalidateQueries({ queryKey: ['my-bookings'] })
      // ...and the map: which rooms and desks it offers for booking.
      void qc.invalidateQueries({ queryKey: ['rooms'] })
      void qc.invalidateQueries({ queryKey: ['level-desks'] })
    },
    onError: (e: Error) => setError(userMessage(e, 'Die Änderung konnte nicht gespeichert werden.')),
  })

  if (loadError) {
    return (
      <ErrorNote
        text={userMessage(loadError, 'Die Einstellungen konnten nicht geladen werden. Bitte gleich noch einmal versuchen.')}
        detail={technicalMessage(loadError)}
      />
    )
  }
  if (isLoading || !data) return <Hint text="Einstellungen werden geladen…" />

  const toggle = (keys: Key[], on: boolean) =>
    setSelected((current) => {
      const next = new Set(current)
      keys.forEach((k) => (on ? next.add(k) : next.delete(k)))
      return next
    })
  const ids = (prefix: 'room' | 'furniture') =>
    [...selected].filter((k) => k.startsWith(`${prefix}:`)).map((k) => k.slice(prefix.length + 1))
  const selectedRooms = ids('room')
  const selectedFurniture = ids('furniture')
  const applyToSelection = (change: { bookable?: Choice; open_plan?: Choice }) =>
    save.mutate(() => updateSelection(buildingId, { rooms: selectedRooms, furniture: selectedFurniture, ...change }), {
      onSuccess: () => setSelected(new Set()),
    })

  return (
    <div className="flex-1 overflow-auto px-4 py-5 sm:px-6">
      <Intro>
        Hier legst du fest, welche Räume und Arbeitsplätze von {data.name} gebucht werden können. Sie kommen aus dem
        gaeco-Gebäudegraph; nichts ist buchbar, bis es freigegeben ist. Die Einstellungen bleiben erhalten, wenn das
        Gebäude im Graph aktualisiert wird.
      </Intro>
      <section className="mb-6 rounded-lg bg-white p-4 shadow-xs">
        <h3 className="mb-3 text-sm font-semibold text-gray-800">Standards für {data.name}</h3>
        <Toggle
          checked={data.rooms_bookable_default}
          disabled={save.isPending}
          onChange={(v) => save.mutate(() => updateBuildingSettings(buildingId, { rooms_bookable_default: v }))}
          label="Alle Räume automatisch freigeben"
          hint="Aus (Standard): ein Raum ist erst buchbar, wenn er unten freigegeben ist – auch neue Räume aus gaeco."
        />
        <Toggle
          checked={data.desks_by_pattern}
          disabled={save.isPending}
          onChange={(v) => save.mutate(() => updateBuildingSettings(buildingId, { desks_by_pattern: v }))}
          label="Möbel am Namen als Arbeitsplatz erkennen („Tisch…“, „Schreibtisch…“)"
          hint="Gilt in freigegebenen Räumen. Aus: nur Möbel, die unten auf „Arbeitsplatz“ stehen."
        />
        {error && <p className="mt-2 text-sm text-red-600">{error}</p>}
      </section>

      {selected.size > 0 && (
        <SelectionBar
          rooms={selectedRooms.length}
          furniture={selectedFurniture.length}
          disabled={save.isPending}
          onApply={applyToSelection}
          onClear={() => setSelected(new Set())}
        />
      )}

      {data.levels.map((level) => (
        <section key={level.id} className="mb-6">
          <div className="mb-2 flex items-center gap-3">
            <h3 className="text-sm font-semibold text-gray-800">{level.name}</h3>
            {level.rooms.length > 0 && (
              <>
                <button
                  disabled={save.isPending}
                  onClick={() => save.mutate(() => updateLevelSetting(level.id, 'yes'))}
                  className="text-xs text-primary hover:underline disabled:opacity-50"
                >
                  Alle Räume freigeben
                </button>
                <button
                  disabled={save.isPending}
                  onClick={() => save.mutate(() => updateLevelSetting(level.id, 'no'))}
                  className="text-xs text-gray-600 hover:underline disabled:opacity-50"
                >
                  Alle sperren
                </button>
              </>
            )}
          </div>
          <table className="w-full overflow-hidden rounded-lg bg-white text-sm shadow-xs">
            <thead className="bg-gray-50 text-left text-xs text-gray-500">
              <tr>
                <th className="w-8 px-3 py-2">
                  <LevelCheckbox level={level} selected={selected} onToggle={toggle} />
                </th>
                <th className="px-3 py-2 font-medium">Raum / Möbel</th>
                <th className="w-24 px-3 py-2 font-medium">Fläche</th>
                <th className="w-48 px-3 py-2 font-medium">Freigabe</th>
                <th className="w-56 px-3 py-2 font-medium">Buchungsart</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {level.rooms.map((room) => (
                <RoomRows
                  key={room.id}
                  room={room}
                  disabled={save.isPending}
                  selected={selected}
                  onToggle={toggle}
                  onRoom={(change) => save.mutate(() => updateRoomSetting(room.id, change))}
                  onFurniture={(id, choice) => save.mutate(() => updateFurnitureSetting(id, choice))}
                />
              ))}
              {level.furniture.length > 0 && (
                <tr className="bg-gray-50">
                  <td colSpan={5} className="px-3 py-1.5 text-xs font-medium text-gray-500">
                    Möbel ohne Raumzuordnung
                  </td>
                </tr>
              )}
              {level.furniture.map((item) => (
                <FurnitureRow
                  key={item.id}
                  item={item}
                  disabled={save.isPending}
                  checked={selected.has(furnitureKey(item.id))}
                  onCheck={(on) => toggle([furnitureKey(item.id)], on)}
                  onChange={(choice) => save.mutate(() => updateFurnitureSetting(item.id, choice))}
                />
              ))}
            </tbody>
          </table>
        </section>
      ))}
    </div>
  )
}

/** What can be done with the selection: release/lock and the booking mode for rooms, desk or not
 *  for furniture. "Auto" hands the choice back to the building settings. */
function SelectionBar({
  rooms,
  furniture,
  disabled,
  onApply,
  onClear,
}: {
  rooms: number
  furniture: number
  disabled: boolean
  onApply: (change: { bookable?: Choice; open_plan?: Choice }) => void
  onClear: () => void
}) {
  const what = [rooms && `${rooms} ${rooms === 1 ? 'Raum' : 'Räume'}`, furniture && `${furniture} Möbel`]
    .filter(Boolean)
    .join(', ')
  const action = (label: string, change: { bookable?: Choice; open_plan?: Choice }, primary = false) => (
    <button
      disabled={disabled}
      onClick={() => onApply(change)}
      className={
        primary
          ? 'btn btn-primary btn-small'
          : 'rounded-sm border border-primary/40 bg-white px-3 py-1 text-xs text-primary hover:bg-primary/10 disabled:opacity-50'
      }
    >
      {label}
    </button>
  )
  return (
    <div className="sticky top-0 z-10 mb-4 flex flex-wrap items-center gap-2 rounded-lg bg-primary/5 px-4 py-2 text-sm text-primary shadow-xs">
      <span className="mr-2 font-medium">{what} ausgewählt</span>
      {rooms > 0 && furniture === 0 && (
        <>
          {action('Freigeben', { bookable: 'yes' }, true)}
          {action('Sperren', { bookable: 'no' })}
          {action('Freigabe: Auto', { bookable: 'auto' })}
          <span className="mx-1 text-primary/40">|</span>
          {action('Nur Arbeitsplätze (Großraum)', { open_plan: 'yes' })}
          {action('Ganzer Raum', { open_plan: 'no' })}
          {action('Buchungsart: Auto', { open_plan: 'auto' })}
        </>
      )}
      {furniture > 0 && rooms === 0 && (
        <>
          {action('Arbeitsplatz', { bookable: 'yes' }, true)}
          {action('Kein Arbeitsplatz', { bookable: 'no' })}
          {action('Auto', { bookable: 'auto' })}
        </>
      )}
      {rooms > 0 && furniture > 0 && (
        <>
          {action('Freigeben / als Arbeitsplatz', { bookable: 'yes' }, true)}
          {action('Sperren / kein Arbeitsplatz', { bookable: 'no' })}
          {action('Auto', { bookable: 'auto' })}
        </>
      )}
      <button onClick={onClear} className="ml-auto text-xs text-primary hover:underline">
        Auswahl aufheben
      </button>
    </div>
  )
}

/** Selects every room of the storey and its furniture without a room. */
function LevelCheckbox({
  level,
  selected,
  onToggle,
}: {
  level: LevelSetting
  selected: Set<Key>
  onToggle: (keys: Key[], on: boolean) => void
}) {
  const keys = [...level.rooms.map((r) => roomKey(r.id)), ...level.furniture.map((f) => furnitureKey(f.id))]
  if (keys.length === 0) return null
  const all = keys.every((k) => selected.has(k))
  return (
    <input
      type="checkbox"
      aria-label={`Alles in ${level.name} auswählen`}
      checked={all}
      onChange={(e) => onToggle(keys, e.target.checked)}
    />
  )
}

function RoomRows({
  room,
  disabled,
  selected,
  onToggle,
  onRoom,
  onFurniture,
}: {
  room: RoomSetting
  disabled: boolean
  selected: Set<Key>
  onToggle: (keys: Key[], on: boolean) => void
  onRoom: (change: { bookable?: Choice; open_plan?: Choice }) => void
  onFurniture: (id: string, choice: Choice) => void
}) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <tr className={selected.has(roomKey(room.id)) ? 'bg-primary/5' : undefined}>
        <td className="px-3 py-2">
          <input
            type="checkbox"
            aria-label={`Raum ${room.name} auswählen`}
            checked={selected.has(roomKey(room.id))}
            onChange={(e) => onToggle([roomKey(room.id)], e.target.checked)}
          />
        </td>
        <td className="px-3 py-2">
          {room.furniture.length > 0 && (
            <button
              onClick={() => setOpen(!open)}
              className="mr-2 text-xs text-gray-500 hover:text-gray-800"
              aria-label={open ? 'Möbel ausblenden' : 'Möbel anzeigen'}
            >
              {open ? '▾' : '▸'}
            </button>
          )}
          <span className="font-medium text-gray-900">{room.name}</span>
          {room.long_name && <span className="ml-2 text-gray-500">{room.long_name}</span>}
          {room.furniture.length > 0 && (
            <span className="ml-2 text-xs text-gray-400">{room.furniture.length} Möbel</span>
          )}
        </td>
        <td className="px-3 py-2 text-gray-600">{room.area != null ? `${room.area} m²` : '—'}</td>
        <td className="px-3 py-2">
          <ChoiceSelect
            value={room.bookable}
            effective={room.is_bookable}
            labels={{ yes: 'Freigegeben', no: 'Gesperrt' }}
            disabled={disabled}
            onChange={(bookable) => onRoom({ bookable })}
          />
        </td>
        <td className="px-3 py-2">
          <ChoiceSelect
            value={room.open_plan}
            effective={room.is_open_plan}
            labels={{ yes: 'Nur Arbeitsplätze (Großraum)', no: 'Ganzer Raum' }}
            disabled={disabled}
            onChange={(open_plan) => onRoom({ open_plan })}
          />
        </td>
      </tr>
      {open &&
        room.furniture.map((item) => (
          <FurnitureRow
            key={item.id}
            item={item}
            indent
            disabled={disabled}
            checked={selected.has(furnitureKey(item.id))}
            onCheck={(on) => onToggle([furnitureKey(item.id)], on)}
            onChange={(choice) => onFurniture(item.id, choice)}
          />
        ))}
    </>
  )
}

function FurnitureRow({
  item,
  indent,
  disabled,
  checked,
  onCheck,
  onChange,
}: {
  item: FurnitureSetting
  indent?: boolean
  disabled: boolean
  checked: boolean
  onCheck: (on: boolean) => void
  onChange: (choice: Choice) => void
}) {
  return (
    <tr className={checked ? 'bg-primary/5' : 'bg-gray-50/50'}>
      <td className="px-3 py-1.5">
        <input
          type="checkbox"
          aria-label={`${item.name} auswählen`}
          checked={checked}
          onChange={(e) => onCheck(e.target.checked)}
        />
      </td>
      <td className={`py-1.5 pr-3 text-gray-700 ${indent ? 'pl-10' : 'pl-3'}`}>
        {item.name}
        {item.matches_pattern && (
          <span className="ml-2 text-xs text-gray-400" title="Passt auf das Namensmuster für Arbeitsplätze">
            (Muster)
          </span>
        )}
      </td>
      <td className="px-3 py-1.5" />
      <td className="px-3 py-1.5">
        <ChoiceSelect
          value={item.bookable}
          effective={item.is_bookable}
          labels={{ yes: 'Arbeitsplatz', no: 'Kein Arbeitsplatz' }}
          disabled={disabled}
          onChange={onChange}
        />
      </td>
      <td className="px-3 py-1.5" />
    </tr>
  )
}

function ChoiceSelect({
  value,
  effective,
  labels = { yes: 'Ja', no: 'Nein' },
  disabled,
  onChange,
}: {
  value: Choice
  effective: boolean
  labels?: { yes: string; no: string }
  disabled: boolean
  onChange: (choice: Choice) => void
}) {
  return (
    <select
      value={value}
      disabled={disabled}
      onChange={(e) => onChange(e.target.value as Choice)}
      className="w-full rounded-sm border border-gray-300 px-2 py-1 text-sm disabled:opacity-50"
    >
      {/* What "auto" amounts to is only known while auto is chosen. */}
      <option value="auto">
        {value === 'auto' ? `Auto (${effective ? labels.yes : labels.no})` : 'Auto'}
      </option>
      <option value="yes">{labels.yes}</option>
      <option value="no">{labels.no}</option>
    </select>
  )
}

function Toggle({
  checked,
  disabled,
  onChange,
  label,
  hint,
}: {
  checked: boolean
  disabled: boolean
  onChange: (value: boolean) => void
  label: string
  hint: ReactNode
}) {
  return (
    <label className="mb-2 flex items-start gap-3 text-sm">
      <input
        type="checkbox"
        className="mt-1"
        checked={checked}
        disabled={disabled}
        onChange={(e) => onChange(e.target.checked)}
      />
      <span>
        <span className="text-gray-800">{label}</span>
        <span className="block text-xs text-gray-500">{hint}</span>
      </span>
    </label>
  )
}

function Hint({ text }: { text: string }) {
  return <div className="flex flex-1 items-center justify-center p-8 text-sm text-gray-400">{text}</div>
}
