// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { useQuery } from '@tanstack/react-query'
import { ReactNode, useEffect } from 'react'
import { getBuildings } from '../api/buildings'
import { Building } from '../types'
import { localDate, TimeWindow } from '../utils/timeWindow'
import { useCurrentUser } from './useCurrentUser'

export function BuildingSelector({
  selectedId,
  onSelect,
  onlyWithGeometry = false,
}: {
  selectedId: string | null
  onSelect: (id: string) => void
  // The navigation offers only buildings with a floor plan.
  onlyWithGeometry?: boolean
}) {
  const { data: all = [] } = useQuery<Building[]>({
    queryKey: ['buildings'],
    queryFn: getBuildings,
  })
  const buildings = onlyWithGeometry ? all.filter((b) => b.has_geometry) : all
  const loaded = all.length > 0
  const known = buildings.some((b) => b.id === selectedId)

  // A remembered or linked building that is gone (or has no plan, for the navigation).
  useEffect(() => {
    if (loaded && selectedId && !known) onSelect('')
  }, [loaded, selectedId, known, onSelect])

  return (
    <select
      value={selectedId ?? ''}
      onChange={(e) => onSelect(e.target.value)}
      aria-label="Gebäude"
      className="border border-gray-300 rounded-lg px-2 py-1.5 text-sm focus:outline-hidden focus:ring-2 focus:ring-primary max-w-xs"
    >
      <option value="" disabled>Gebäude wählen…</option>
      {buildings.map((b) => (
        <option key={b.id} value={b.id}>{b.name}</option>
      ))}
    </select>
  )
}

/** Date and times of the window that lists, map and booking dialog work with. */
export function TimeWindowInputs({
  value,
  onChange,
}: {
  value: TimeWindow
  onChange: (window: TimeWindow) => void
}) {
  const input = 'rounded-lg border border-gray-300 px-2 py-1.5 text-sm'
  return (
    <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Zeitraum">
      <span className="text-xs font-medium text-gray-500">Zeitraum</span>
      <input
        type="date"
        aria-label="Datum"
        min={localDate(new Date())}
        value={value.date}
        onChange={(e) => onChange({ ...value, date: e.target.value })}
        className={input}
      />
      <input
        type="time"
        aria-label="Von"
        step={900}
        value={value.from}
        onChange={(e) => onChange({ ...value, from: e.target.value })}
        className={input}
      />
      <span className="text-gray-400">–</span>
      <input
        type="time"
        aria-label="Bis"
        step={900}
        value={value.to}
        onChange={(e) => onChange({ ...value, to: e.target.value })}
        className={input}
      />
    </div>
  )
}

export function AppHeader({ title, children }: { title: string; children?: ReactNode }) {
  const { data: user } = useCurrentUser()
  return (
    <header className="bg-white border-b px-5 py-3 flex flex-wrap items-center gap-x-4 gap-y-2 shrink-0">
      <span className="font-bold text-gray-900 text-lg">{title}</span>
      {children}
      {user && <span className="ml-auto text-sm text-gray-600">{user.name}</span>}
    </header>
  )
}

/** One or two sentences at the top of a view: what it shows and what it is for. */
export function Intro({ children }: { children: ReactNode }) {
  return <p className="mb-4 max-w-3xl text-sm text-gray-600">{children}</p>
}

/** The key numbers of a view as small cards; they wrap on narrow screens. */
export function Facts({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="mb-5 grid grid-cols-2 gap-2 sm:grid-cols-[repeat(auto-fill,minmax(9rem,1fr))]">
      {items.map(([label, value]) => (
        <div key={label} className="rounded-lg bg-white px-3 py-2 shadow-xs">
          <dt className="text-xs text-gray-500">{label}</dt>
          <dd className="text-lg font-semibold text-gray-900">{value}</dd>
        </div>
      ))}
    </dl>
  )
}

/** Extra content behind a summary line ("Technische Details"), closed by default. */
export function Disclosure({ summary, children }: { summary: string; children: ReactNode }) {
  return (
    <details className="group text-xs">
      <summary className="flex cursor-pointer list-none items-center gap-1 text-gray-500 hover:text-gray-800">
        <span className="inline-block w-3 transition-transform group-open:rotate-90">▸</span>
        {summary}
      </summary>
      <div className="mt-1.5 pl-4">{children}</div>
    </details>
  )
}

/** Label/value rows, e.g. the ids under "Technische Details"; long ids wrap. */
export function Fields({ rows }: { rows: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-1 gap-x-3 gap-y-1 sm:grid-cols-[max-content_minmax(0,1fr)]">
      {rows.map(([label, value]) => (
        <div key={label} className="contents">
          <dt className="text-gray-500">{label}</dt>
          <dd className="mb-1 font-mono text-gray-800 [overflow-wrap:anywhere] sm:mb-0">{value || '—'}</dd>
        </div>
      ))}
    </dl>
  )
}

/**
 * Asks before something that cannot be undone, in place instead of a browser dialog: the text,
 * "Abbrechen" (focused, also Escape) and the action.
 */
export function ConfirmBar({
  text,
  action,
  busyLabel,
  busy = false,
  onConfirm,
  onCancel,
}: {
  text: string
  action: string
  busyLabel?: string
  busy?: boolean
  onConfirm: () => void
  onCancel: () => void
}) {
  return (
    <div
      role="alertdialog"
      aria-label={text}
      onKeyDown={(e) => {
        if (e.key === 'Escape' && !busy) onCancel()
      }}
      className="flex flex-wrap items-center gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-900"
    >
      <span className="min-w-0 flex-1">{text}</span>
      <button type="button" autoFocus onClick={onCancel} disabled={busy} className="btn btn-outlined btn-small">
        Abbrechen
      </button>
      <button
        type="button"
        onClick={onConfirm}
        disabled={busy}
        className="btn btn-small bg-red-600 text-white hover:bg-red-700"
      >
        {busy ? (busyLabel ?? action) : action}
      </button>
    </div>
  )
}

/** A view without content yet: what is missing and what to do about it. */
export function EmptyState({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-1 items-center justify-center p-8">
      <div className="max-w-md text-center">
        <p className="font-medium text-gray-700">{title}</p>
        {children && <div className="mt-1 text-sm text-gray-500">{children}</div>}
      </div>
    </div>
  )
}

/** Instead of "choose a building" while no use case is assigned to the app. */
export function NoUseCase() {
  return (
    <EmptyState title="Der Raumbuchung ist noch kein Use Case zugewiesen.">
      Ein Administrator weist ihn in der PlatformConfig zu. Danach erscheinen hier die Gebäude aus diesem Use Case.
    </EmptyState>
  )
}

/** A failed load: what did not work in German; the service's own text under "Technische Details". */
export function ErrorNote({ text, detail }: { text: string; detail?: string }) {
  return (
    <div role="alert" className="m-6 max-w-xl space-y-2 rounded-lg border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-900">
      <p>{text}</p>
      {detail && (
        <Disclosure summary="Technische Details">
          <span className="font-mono text-gray-700 [overflow-wrap:anywhere]">{detail}</span>
        </Disclosure>
      )}
    </div>
  )
}
