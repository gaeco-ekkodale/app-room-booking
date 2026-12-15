// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { useEffect, useState } from 'react'
import { Link, Route, Routes, useSearchParams } from 'react-router-dom'
import { AdminView } from './components/AdminView'
import { AllBookings } from './components/AllBookings'
import { OccupancyView } from './components/OccupancyView'
import { getSpaceByNode } from './api/spaces'
import { PluginShell } from './shared/PluginShell'
import type { PluginProps } from './shared/plugin'
import { AppHeader, BuildingSelector, EmptyState, NoUseCase, TimeWindowInputs } from './shared/components'
import { readLastBuilding, rememberBuilding } from './shared/lastBuilding'
import { useNoUseCase } from './shared/useAssignedUseCases'
import { navigationLink, windowFromQuery } from './shared/routing'
import { useCurrentUser } from './shared/useCurrentUser'
import { defaultWindow, TimeWindow, toIsoRange } from './utils/timeWindow'
import './index.css'

type Tab = 'availability' | 'mine' | 'admin'

/**
 * Menu entry "Raumbuchung" - exposed via module federation as ./BookingApp.
 *
 * Works without any floor plan: rooms and desks come from the gaeco graph and are booked from
 * lists. Routes are relative; the host mounts the module under its route (VITE_BOOKING_PATH).
 * A room or desk selected elsewhere in the shell opens its building; the viewer "Buchung" next to
 * the app books it.
 */
function BookingPage({ selection }: PluginProps) {
  const [params] = useSearchParams()
  // A link (from the navigation) wins; otherwise the building chosen last, in either entry.
  const [buildingId, setBuildingId] = useState<string | null>(
    () => params.get('building') ?? readLastBuilding(),
  )
  const selectBuilding = (id: string) => setBuildingId(id || null)
  // Remember every building shown - also one that came with a link. A building the navigation
  // drops (no floor plan) stays remembered for the booking app.
  useEffect(() => {
    if (buildingId) rememberBuilding(buildingId)
  }, [buildingId])
  const selectedNode = selection?.nodeId ?? null
  useEffect(() => {
    if (!selectedNode) return
    let current = true
    getSpaceByNode(selectedNode, null)
      .then((space) => {
        if (current && space?.building_id) setBuildingId(space.building_id)
      })
      .catch(() => undefined) // a node RoomBooking does not know changes nothing
    return () => {
      current = false
    }
  }, [selectedNode])
  const [window, setWindow] = useState<TimeWindow>(() => windowFromQuery(params) ?? defaultWindow())
  const [tab, setTab] = useState<Tab>(() => (params.get('tab') === 'mine' ? 'mine' : 'availability'))
  const range = toIsoRange(window)
  const { data: user } = useCurrentUser()
  // Asked on every open, also with a remembered building: it starts the readers of use cases assigned since.
  const noUseCase = useNoUseCase()
  const tabs: [Tab, string][] = [
    ['availability', 'Verfügbarkeit'],
    ['mine', 'Meine Buchungen'],
    ...(user?.role === 'admin' ? ([['admin', 'Verwaltung']] as [Tab, string][]) : []),
  ]

  return (
    <>
      <AppHeader title="Raumbuchung">
        <BuildingSelector selectedId={buildingId} onSelect={selectBuilding} />
        <TimeWindowInputs value={window} onChange={setWindow} />
        <nav className="flex gap-1" aria-label="Bereiche">
          {tabs.map(([key, label]) => (
            <button
              key={key}
              onClick={() => setTab(key)}
              aria-current={tab === key ? 'page' : undefined}
              className={`rounded-lg px-3 py-1.5 text-sm font-medium ${
                tab === key ? 'bg-primary/10 text-primary' : 'text-gray-600 hover:bg-gray-100'
              }`}
            >
              {label}
            </button>
          ))}
        </nav>
        <Link
          to={navigationLink({ buildingId: buildingId ?? undefined, window })}
          className="text-sm text-primary hover:underline"
        >
          Zur Navigation (Grundriss)
        </Link>
      </AppHeader>
      <main className="flex flex-1 overflow-hidden">
        {tab === 'mine' && <AllBookings />}
        {tab === 'admin' && !buildingId && <ChooseBuilding noUseCase={noUseCase} />}
        {tab === 'admin' && buildingId && <AdminView key={buildingId} buildingId={buildingId} />}
        {tab === 'availability' && !buildingId && <ChooseBuilding noUseCase={noUseCase} />}
        {tab === 'availability' && buildingId && !range && (
          <EmptyState title="Der Zeitraum ist ungültig.">Das Ende muss nach dem Beginn liegen.</EmptyState>
        )}
        {tab === 'availability' && buildingId && range && (
          <OccupancyView buildingId={buildingId} start={range.start} end={range.end} />
        )}
      </main>
    </>
  )
}

function ChooseBuilding({ noUseCase }: { noUseCase: boolean }) {
  if (noUseCase) return <NoUseCase />
  return (
    <EmptyState title="Bitte oben ein Gebäude wählen.">
      Zur Auswahl stehen die Gebäude aus dem gaeco-Gebäudegraph – mit ihren Geschossen, Räumen und
      Arbeitsplätzen. Die Raumbuchung führt keine eigene Raumliste.
    </EmptyState>
  )
}

export default function BookingApp(props: PluginProps) {
  return (
    <PluginShell>
      <Routes>
        <Route path="/*" element={<BookingPage {...props} />} />
      </Routes>
    </PluginShell>
  )
}
