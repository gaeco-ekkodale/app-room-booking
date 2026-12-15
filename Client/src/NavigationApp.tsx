// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { useEffect, useRef, useState } from 'react'
import { Link, Route, Routes, useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { getMyBookings } from './api/bookings'
import { getBuilding, getBuildings } from './api/buildings'
import { getSpaceByNode } from './api/spaces'
import { IndoorMap } from './components/IndoorMap'
import { PluginShell } from './shared/PluginShell'
import { AppHeader, BuildingSelector, EmptyState, ErrorNote, NoUseCase, TimeWindowInputs } from './shared/components'
import { readLastBuilding, rememberBuilding } from './shared/lastBuilding'
import type { PluginProps } from './shared/plugin'
import { useNoUseCase } from './shared/useAssignedUseCases'
import { bookingLink, windowFromQuery } from './shared/routing'
import { Booking, Building } from './types'
import { technicalMessage, userMessage } from './utils/messages'
import { defaultWindow, TimeWindow, toIsoRange } from './utils/timeWindow'
import './index.css'

/**
 * Menu entry "Navigation" - exposed via module federation as ./NavigationApp.
 *
 * Indoor map with storey switcher and routing. Only meaningful for buildings with geometry (an IFC
 * model uploaded through the IFC Importer). ?building=<id> preselects a building, so the booking
 * app can link here. A room or desk picked on the map becomes the shell's selection; a room or
 * desk selected elsewhere (another app, a viewer) becomes the destination on the map.
 */
function NavigationPage({ selection, select }: PluginProps) {
  const [params] = useSearchParams()
  // A link wins; otherwise the building chosen last, in either entry.
  const [buildingId, setBuildingId] = useState<string | null>(
    () => params.get('building') ?? readLastBuilding(),
  )
  const selectBuilding = (id: string) => setBuildingId(id || null)
  // Remember every building shown - also one that came with a link. A building the navigation
  // drops (no floor plan) stays remembered for the booking app.
  useEffect(() => {
    if (buildingId) rememberBuilding(buildingId)
  }, [buildingId])
  // The destination: from a link, or the room or desk selected elsewhere.
  const [focus, setFocus] = useState(() => ({ room: params.get('room'), desk: params.get('desk') }))
  const picked = useRef<string | null>(null)
  const selectedNode = selection?.nodeId ?? null
  useEffect(() => {
    if (!selectedNode || selectedNode === picked.current) return
    let current = true
    getSpaceByNode(selectedNode, null)
      .then((space) => {
        if (!current || !space?.building_id) return
        setBuildingId(space.building_id)
        setFocus(space.kind === 'desk' ? { room: null, desk: space.id } : { room: space.id, desk: null })
      })
      .catch(() => undefined) // a node RoomBooking does not know is no destination
    return () => {
      current = false
    }
  }, [selectedNode])
  const onSelectNode = (nodeId: string) => {
    picked.current = nodeId
    select?.({ nodeId })
  }
  // The map is coloured for this window; a link from the list brings the list's window.
  const [window, setWindow] = useState<TimeWindow>(() => windowFromQuery(params) ?? defaultWindow())
  const range = toIsoRange(window)
  const { data: buildings, error: buildingsError } = useQuery<Building[]>({
    queryKey: ['buildings'],
    queryFn: getBuildings,
  })
  const withPlan = buildings?.filter((b) => b.has_geometry) ?? []
  // A floor plan on its way: the IFC model is read or converted right now.
  const converting = buildings?.some((b) => b.geometry_status === 'waiting' || b.geometry_status === 'converting') ?? false

  const noUseCase = useNoUseCase()

  const { data: myBookings = [] } = useQuery<Booking[]>({
    queryKey: ['my-bookings'],
    queryFn: getMyBookings,
  })
  const { data: building, isLoading } = useQuery<Building>({
    queryKey: ['building', buildingId],
    queryFn: () => getBuilding(buildingId!),
    enabled: !!buildingId,
  })

  return (
    <>
      <AppHeader title="Navigation">
        <BuildingSelector selectedId={buildingId} onSelect={selectBuilding} onlyWithGeometry />
        <TimeWindowInputs value={window} onChange={setWindow} />
        <nav className="flex gap-3 text-sm" aria-label="Raumbuchung">
          <Link
            to={bookingLink({ buildingId: buildingId ?? undefined, window })}
            className="text-primary hover:underline"
          >
            Zur Raumbuchung
          </Link>
          <Link
            to={bookingLink({ buildingId: buildingId ?? undefined, tab: 'mine', window })}
            className="text-primary hover:underline"
          >
            Meine Buchungen
          </Link>
        </nav>
      </AppHeader>
      <main className="flex-1 flex overflow-hidden">
        {buildingsError && (
          <ErrorNote
            text={userMessage(buildingsError, 'Die Gebäude konnten nicht geladen werden. Bitte gleich noch einmal versuchen.')}
            detail={technicalMessage(buildingsError)}
          />
        )}
        {!buildingId && buildings && withPlan.length === 0 && noUseCase && <NoUseCase />}
        {!buildingId && buildings && withPlan.length === 0 && !noUseCase && (
          <EmptyState
            title={converting ? 'Der Grundriss wird gerade erzeugt.' : 'Noch kein Gebäude hat einen Grundriss.'}
          >
            {converting
              ? 'Die Raumbuchung liest das IFC-Modell und zeichnet daraus die Geschosse – das dauert einen Moment.'
              : 'Er entsteht, sobald im IFC Importer ein IFC-Modell mit Räumen für ein Gebäude hochgeladen ist. Buchen geht auch ohne Grundriss: in der Raumbuchung.'}
          </EmptyState>
        )}
        {!buildingId && withPlan.length > 0 && (
          <EmptyState title="Bitte oben ein Gebäude wählen.">
            Die Navigation zeigt den Grundriss aus dem IFC-Modell, Geschoss für Geschoss: welche Arbeitsplätze und
            Räume frei sind, und den Weg dorthin.
          </EmptyState>
        )}
        {buildingId && isLoading && <EmptyState title="Grundriss wird geladen…" />}
        {building && !building.has_geometry && (
          <EmptyState title="Für dieses Gebäude gibt es noch keinen Grundriss.">
            Er entsteht aus einem IFC-Modell mit Räumen, das im IFC Importer hochgeladen wird.
          </EmptyState>
        )}
        {building?.has_geometry && (
          <IndoorMap
            key={`${building.id}/${focus.room ?? ''}/${focus.desk ?? ''}`}
            building={building}
            bookings={myBookings.filter((b) => b.building_id === building.id)}
            destinationRoomId={focus.room}
            destinationDeskId={focus.desk}
            window={range}
            onSelectNode={onSelectNode}
          />
        )}
      </main>
    </>
  )
}

export default function NavigationApp(props: PluginProps) {
  return (
    <PluginShell>
      <Routes>
        <Route path="/*" element={<NavigationPage {...props} />} />
      </Routes>
    </PluginShell>
  )
}
