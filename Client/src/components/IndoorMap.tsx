// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { useEffect, useRef, useState, useCallback, useMemo } from 'react'
import * as maplibregl from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Booking, Building, Desk, Level, PlaceStatus, Room, GeoJSONFeature, CATEGORY_COLOR, UNBOOKABLE_CATEGORIES } from '../types'
import { ConfirmBar } from '../shared/components'
import { bookingSubject, categoryLabel, count, formatWindow, levelLabel } from '../utils/labels'
import { userMessage } from '../utils/messages'
import { notify } from '../features/progress/progressBoard'
import { getLevels } from '../api/buildings'
import { getDesk, getDesksOfLevel } from '../api/desks'
import { getOccupancy } from '../api/occupancy'
import { cancelBooking } from '../api/bookings'
import { ContextMenu } from './ContextMenu'
import { getRoom, getRooms } from '../api/rooms'
import { BookingModal } from './BookingModal'
import { LevelSwitcher } from './LevelSwitcher'
import { RoomPanel } from './RoomPanel'
import { BuildingBookingsPanel } from './BuildingBookingsPanel'
import { buildNavGraph, findPath, buildPathCoords, routeLegs, unitAt, type Coord } from '../utils/navigation'
import { featureName, roomLabel, unitLabel } from '../utils/roomLabel'

interface Props {
  building: Building
  bookings: Booking[]
  // Deep link from the booking app (?room=): opens the navigation with this room as the
  // destination; the first room clicked becomes the start.
  destinationRoomId?: string | null
  // ...or a desk (?desk=): its room becomes the destination and the desk is outlined.
  destinationDeskId?: string | null
  /** The window the map is coloured for and the booking dialog starts with (null: invalid). */
  window?: { start: string; end: string } | null
  /** Told the graph node of a room or desk the user picks, for the shell's selection. */
  onSelectNode?: (nodeId: string) => void
}

// ── MapLibre source / layer IDs ──────────────────────────────────────────────
const SOURCE_ID = 'imdf-units'
const SOURCE_OPENINGS = 'imdf-openings'
const SOURCE_NAV = 'nav-route'

const FILL_LAYER = 'units-fill'
const LINE_LAYER = 'units-line'
const OPENING_FILL = 'openings-fill'
const OPENING_LINE = 'openings-line'
const HIGHLIGHT_LAYER = 'units-highlight'
const NAV_LINE_LAYER = 'nav-route-line'
const NAV_START_LAYER = 'nav-start-hl'
const NAV_END_LAYER = 'nav-end-hl'
// Furniture of the storey, coloured by its status in the chosen window; only free desks are
// clickable, the rest is click-through to the room below.
const SOURCE_FIXTURES = 'imdf-fixtures'
const FIXTURE_FILL = 'fixtures-fill'
const FIXTURE_LINE = 'fixtures-line'
// Rooms booked as a whole, tinted by their status in the window.
const SOURCE_ROOM_STATUS = 'room-status'
const ROOM_STATUS_FILL = 'room-status-fill'

/** Status colours: free, booked by someone else, booked by me, not bookable. */
const STATUS_COLOR = { free: '#16a34a', busy: '#dc2626', mine: '#2563eb', none: '#9ca3af' }
const statusExpr = (property: string) => [
  'match', ['get', property],
  'free', STATUS_COLOR.free,
  'busy', STATUS_COLOR.busy,
  'mine', STATUS_COLOR.mine,
  STATUS_COLOR.none,
]

const statusOf = (place: { free: boolean; my_booking_id: string | null }): PlaceStatus =>
  place.my_booking_id ? 'mine' : place.free ? 'free' : 'busy'

type AppMode = 'booking' | 'navigation'

function buildColorExpr(): maplibregl.DataDrivenPropertyValueSpecification<string> {
  const expr: unknown[] = ['case']
  for (const [cat, color] of Object.entries(CATEGORY_COLOR)) {
    expr.push(['==', ['get', 'category'], cat], color)
  }
  expr.push('#DDDDDD')
  return expr as maplibregl.DataDrivenPropertyValueSpecification<string>
}

/** A desk as start or destination of a route: the route runs to the desk inside its room. */
type NavDesk = { gid: string; name: string; point: Coord }

/** A desk (furniture by GlobalId) as a route endpoint: the room it stands in, and where it is. */
function navDeskOf(
  gid: string,
  name: string | null,
  fixtures: GeoJSONFeature[],
  units: GeoJSONFeature[],
): { unit: string; desk: NavDesk } | null {
  const f = fixtures.find((x) => (x.id ?? '') === gid)
  const point = (f?.properties['display_point'] as { coordinates?: Coord } | undefined)?.coordinates
  if (!f || !point) return null
  const unit = unitAt(units, point, f.properties['level_id'] as string)
  return unit ? { unit, desk: { gid, name: name || featureName(f) || 'Arbeitsplatz', point } } : null
}

/** Zooms the map to a polygon feature; false if it has none. */
function fitPolygon(map: maplibregl.Map, feature: GeoJSONFeature | undefined, padding: number): boolean {
  if (feature?.geometry?.type !== 'Polygon') return false
  const coords = feature.geometry.coordinates[0] as [number, number][]
  const lngs = coords.map(([lng]) => lng)
  const lats = coords.map(([, lat]) => lat)
  map.fitBounds(
    [[Math.min(...lngs), Math.min(...lats)], [Math.max(...lngs), Math.max(...lats)]],
    { padding, maxZoom: 22, duration: 600 },
  )
  return true
}

/** The GlobalId of a desk (any status) under the pointer, if any - a route can lead to it. */
function deskFixtureAt(map: maplibregl.Map, point: maplibregl.PointLike, desks: Map<string, Desk>): string | null {
  return (
    map
      .queryRenderedFeatures(point, { layers: [FIXTURE_FILL] })
      .map((f) => f.properties?.['id'] as string | undefined)
      .find((id) => !!id && desks.has(id)) ?? null
  )
}

/** The GlobalId of a free desk under the pointer, if any. */
function bookableFixtureAt(map: maplibregl.Map, point: maplibregl.PointLike): string | null {
  const hit = map
    .queryRenderedFeatures(point, { layers: [FIXTURE_FILL] })
    .find((f) => f.properties?.['status'] === 'free')
  return (hit?.properties?.['id'] as string | undefined) ?? null
}

export function IndoorMap({ building, bookings, destinationRoomId, destinationDeskId, window, onSelectNode }: Props) {
  const mapContainer = useRef<HTMLDivElement>(null)
  const mapRef = useRef<maplibregl.Map | null>(null)
  // HTML markers for room labels and POI — no glyph server required
  const markersRef = useRef<maplibregl.Marker[]>([])

  // One-shot "style ready" flag. MapLibre's `map.on('load')` fires exactly once
  // and `isStyleLoaded()` flickers to false after every setData(), so we latch
  // readiness ourselves. The state drives effect re-runs; the ref lets
  // imperative handlers (clicks) read readiness without a render dependency.
  const [styleReady, setStyleReady] = useState(false)
  const styleReadyRef = useRef(false)

  const [selectedLevel, setSelectedLevel] = useState<Level | null>(null)
  const [selectedRoom, setSelectedRoom] = useState<Room | null>(null)
  const [selectedDesk, setSelectedDesk] = useState<Desk | null>(null)
  // The desk a link points at, outlined on the map (IFC GlobalId).
  const [targetDeskGid, setTargetDeskGid] = useState<string | null>(null)
  // A desk to zoom to once its storey is drawn (jump from a booking, or a link).
  const pendingDeskRef = useRef<string | null>(null)
  const selectedLevelRef = useRef<Level | null>(null)
  // Desks of the storey by IFC GlobalId - the fixtures' ids. A ref, for the stable click handler.
  const desksByGidRef = useRef<Map<string, Desk>>(new Map())
  const [pendingJumpImdfId, setPendingJumpImdfId] = useState<string | null>(null)
  const pendingJumpRef = useRef<string | null>(null)

  // navigation
  const [mode, setMode] = useState<AppMode>('booking')
  // Single atomic selection state — functional updates in the click handler
  // ensure we always read the latest value, avoiding stale-ref races.
  // start / end are units (graph nodes); a desk picked as endpoint rides along with its room.
  type NavSelect = { start: string; end: string | null; startDesk?: NavDesk; endDesk?: NavDesk } | null
  const [navSelect, setNavSelect] = useState<NavSelect>(null)

  const navStartId = navSelect?.start ?? null
  const navEndId = navSelect?.end ?? null

  const modeRef = useRef<AppMode>('booking')
  // Destination preset by a deep link, waiting for the start to be clicked.
  type NavEnd = { unit: string; desk?: NavDesk }
  const [presetEnd, setPresetEnd] = useState<NavEnd | null>(null)
  const presetEndRef = useRef<NavEnd | null>(null)
  const destinationHandled = useRef<string | null>(null)
  const roomsRef = useRef<Room[]>([])

  const { data: allLevels = [] } = useQuery({
    queryKey: ['levels', building.id],
    queryFn: () => getLevels(building.id),
  })
  // Only storeys of the floor plan: a building from the graph may also have storeys created by
  // hand without any geometry (they are bookable from the list, but there is nothing to draw).
  const levels = useMemo(() => allLevels.filter((l: Level) => !!l.imdf_id), [allLevels])

  const { data: rooms = [] } = useQuery({
    queryKey: ['rooms', selectedLevel?.id],
    queryFn: () => getRooms(selectedLevel?.id),
    enabled: !!selectedLevel,
  })

  const { data: levelDesks = [] } = useQuery({
    queryKey: ['level-desks', selectedLevel?.id],
    queryFn: () => getDesksOfLevel(selectedLevel?.id ?? ''),
    enabled: !!selectedLevel,
  })

  // Who has what in the window - the same query as the list, so a booking refreshes both.
  const { data: occupancy } = useQuery({
    queryKey: ['occupancy', building.id, window?.start, window?.end],
    queryFn: () => getOccupancy(building.id, window!.start, window!.end),
    enabled: !!window,
  })
  const placeStatus = useMemo(() => {
    const rooms = new Map<string, PlaceStatus>()
    const desks = new Map<string, PlaceStatus>()
    // My booking per room / desk in the window - what a right click cancels.
    const mine = new Map<string, string>()
    const note = (place: { id: string; my_booking_id: string | null }) => {
      if (place.my_booking_id) mine.set(place.id, place.my_booking_id)
    }
    for (const level of occupancy?.levels ?? []) {
      for (const room of level.rooms) {
        if (!room.is_open_plan) {
          rooms.set(room.id, statusOf(room))
          note(room)
        }
        room.desks.forEach((d) => {
          desks.set(d.id, statusOf(d))
          note(d)
        })
      }
      level.desks.forEach((d) => {
        desks.set(d.id, statusOf(d))
        note(d)
      })
    }
    return { rooms, desks, mine }
  }, [occupancy])
  const mineRef = useRef<Map<string, string>>(new Map())
  useEffect(() => { mineRef.current = placeStatus.mine }, [placeStatus])

  // Right-click menu: on a booking in the panel, or on my desk / room on the map.
  type Menu = { x: number; y: number; title: string; bookingId: string; booking?: Booking }
  const [menu, setMenu] = useState<Menu | null>(null)
  const closeMenu = useCallback(() => setMenu(null), [])
  const qc = useQueryClient()
  // Cancelling asks first, in a bar over the map (no browser dialog).
  const [confirmCancel, setConfirmCancel] = useState<{ bookingId: string; text: string } | null>(null)
  const [cancelling, setCancelling] = useState(false)
  function askCancel(bookingId: string, name?: string) {
    // Name place and time: on the map, a place can hold more than one of my bookings in the window.
    const booking = bookings.find((b) => b.id === bookingId)
    const what = booking ? bookingSubject(booking) : name
    const when = booking ? formatWindow(booking.start_time, booking.end_time) : ''
    setConfirmCancel({ bookingId, text: `Buchung ${[what, when].filter(Boolean).join(', ')} stornieren?` })
  }
  async function cancel(bookingId: string) {
    setCancelling(true)
    try {
      await cancelBooking(bookingId)
      notify({ severity: 'success', title: 'Buchung storniert – der Platz ist wieder frei.' })
      await Promise.all([
        qc.invalidateQueries({ queryKey: ['my-bookings'] }),
        qc.invalidateQueries({ queryKey: ['occupancy'] }),
      ])
    } catch (error) {
      notify({ severity: 'error', title: userMessage(error, 'Die Buchung konnte nicht storniert werden.') })
    } finally {
      setCancelling(false)
      setConfirmCancel(null)
    }
  }

  // Stable references – useMemo ensures ?. [] fallback doesn't create a new
  // array each render, which would make downstream useMemo/useCallback deps fire
  // on every render.
  const unitFeatures = useMemo<GeoJSONFeature[]>(
    () => building.imdf_data?.unit?.features ?? [],
    [building.imdf_data],
  )
  const openingFeatures = useMemo<GeoJSONFeature[]>(
    () => building.imdf_data?.opening?.features ?? [],
    [building.imdf_data],
  )
  const fixtureFeatures = useMemo<GeoJSONFeature[]>(
    () => building.imdf_data?.fixture?.features ?? [],
    [building.imdf_data],
  )
  const relationshipFeatures = useMemo<GeoJSONFeature[]>(
    () => building.imdf_data?.relationship?.features ?? [],
    [building.imdf_data],
  )

  // Build navigation graph once from all IMDF data
  const navGraph = useMemo(
    () => buildNavGraph(unitFeatures, relationshipFeatures, openingFeatures),
    [unitFeatures, relationshipFeatures, openingFeatures],
  )

  const featuresForLevel = useCallback(
    (level: Level | null) => {
      if (!level?.imdf_id) return []
      return unitFeatures.filter((f) => f.properties['level_id'] === level.imdf_id)
    },
    [unitFeatures],
  )

  const openingsForLevel = useCallback(
    (level: Level | null) => {
      if (!level?.imdf_id) return []
      return openingFeatures.filter((f) => f.properties['level_id'] === level.imdf_id)
    },
    [openingFeatures],
  )

  // For the stable click handler: furniture and rooms of the floor plan.
  const navFeaturesRef = useRef({ fixtures: fixtureFeatures, units: unitFeatures })
  useEffect(() => {
    navFeaturesRef.current = { fixtures: fixtureFeatures, units: unitFeatures }
  }, [fixtureFeatures, unitFeatures])

  useEffect(() => { roomsRef.current = rooms }, [rooms])
  useEffect(() => { selectedLevelRef.current = selectedLevel }, [selectedLevel])
  useEffect(() => { modeRef.current = mode }, [mode])

  // ── Pathfinding — only when the endpoints or the graph change ────────────
  // Does NOT depend on selectedLevel; the path between two rooms is the same
  // regardless of which floor is currently displayed.
  const navPath = useMemo(
    () => (navSelect?.start && navSelect?.end ? findPath(navGraph, navSelect.start, navSelect.end) : null),
    [navSelect, navGraph],
  )
  const navNoPath = !!navSelect?.start && !!navSelect?.end && navPath === null

  // ── Route display — on a new path OR a level switch ──────────────────────
  useEffect(() => {
    const map = mapRef.current
    if (!map || !styleReady) return
    const navSource = map.getSource(SOURCE_NAV) as maplibregl.GeoJSONSource | undefined
    if (!navSource) return

    const path = navPath
    const start = navSelect?.start ?? null
    // A deep-linked destination is outlined while it waits for the start.
    const end = navSelect?.end ?? presetEnd?.unit ?? null
    const levelId = selectedLevel?.imdf_id ?? null

    // Endpoint highlights are independent of the route line: the green start
    // marker must show as soon as a start is picked, before an end exists.
    map.setFilter(NAV_START_LAYER,
      start && levelId && navGraph.levelOf.get(start) === levelId
        ? ['==', ['get', 'id'], start]
        : ['==', ['get', 'id'], '__none__'],
    )
    map.setFilter(NAV_END_LAYER,
      end && levelId && navGraph.levelOf.get(end) === levelId
        ? ['==', ['get', 'id'], end]
        : ['==', ['get', 'id'], '__none__'],
    )

    // Route line only once a full path between both endpoints exists.
    if (path && levelId && start && end) {
      const coords = buildPathCoords(path, navGraph, openingFeatures, levelId, {
        start: navSelect?.startDesk?.point,
        end: navSelect?.endDesk?.point,
      })
      const route: GeoJSON.Feature<GeoJSON.LineString> = {
        type: 'Feature',
        geometry: { type: 'LineString', coordinates: coords },
        properties: {},
      }
      navSource.setData(coords.length >= 2 ? route : { type: 'FeatureCollection', features: [] })
    } else {
      navSource.setData({ type: 'FeatureCollection', features: [] })
    }
  }, [navSelect, navPath, presetEnd, navGraph, selectedLevel, openingFeatures, styleReady])

  function clearPreset() {
    presetEndRef.current = null
    setPresetEnd(null)
  }

  function switchMode(next: AppMode) {
    setMode(next)
    if (next === 'navigation') {
      setSelectedRoom(null)
      pendingJumpRef.current = null
      setPendingJumpImdfId(null)
      const map = mapRef.current
      if (map && styleReadyRef.current) map.setFilter(HIGHLIGHT_LAYER, ['==', ['get', 'id'], '__none__'])
    } else {
      clearPreset()
      setNavSelect(null)
      const map = mapRef.current
      if (map && styleReadyRef.current) {
        const src = map.getSource(SOURCE_NAV) as maplibregl.GeoJSONSource | undefined
        src?.setData({ type: 'FeatureCollection', features: [] })
        map.setFilter(NAV_START_LAYER, ['==', ['get', 'id'], '__none__'])
        map.setFilter(NAV_END_LAYER, ['==', ['get', 'id'], '__none__'])
      }
    }
  }

  function clearNav() {
    clearPreset()
    setNavSelect(null)
  }

  // ── Booking mode: jump to room from bookings panel ───────────────────────
  // Shows a desk: switches to its storey if needed, outlines it and zooms to it.
  function showDesk(gid: string, level: Level) {
    setTargetDeskGid(gid)
    setSelectedRoom(null)
    const map = mapRef.current
    if (map && styleReadyRef.current) map.setFilter(HIGHLIGHT_LAYER, ['==', ['get', 'id'], '__none__'])
    if (level.id === selectedLevelRef.current?.id && map && styleReadyRef.current) {
      fitPolygon(map, fixtureFeatures.find((f) => (f.id ?? '') === gid), 150)
    } else {
      pendingDeskRef.current = gid
      setSelectedLevel(level)
    }
  }

  // A booking in the panel: a desk is shown as the desk, a room as the room.
  function jumpToBooking(booking: Booking) {
    if (!booking.desk_id) return jumpToRoom(booking)
    getDesk(booking.desk_id)
      .then((desk) => {
        const level = levels.find((l: Level) => l.id === desk.level_id)
        if (desk.global_id && level) showDesk(desk.global_id, level)
        else jumpToRoom(booking)
      })
      .catch(() => jumpToRoom(booking))
  }

  function jumpToRoom(booking: Booking) {
    if (!booking.room_imdf_id) return
    const imdfId = booking.room_imdf_id

    let level = levels.find((l: Level) => l.id === booking.level_id)
    if (!level) {
      const imdfFeature = unitFeatures.find((f) => (f.id ?? '') === imdfId)
      const imdfLevelId = imdfFeature?.properties?.['level_id'] as string | undefined
      if (imdfLevelId) level = levels.find((l: Level) => l.imdf_id === imdfLevelId)
    }
    if (!level) return

    if (level.id === selectedLevel?.id) {
      const map = mapRef.current
      const room = roomsRef.current.find((r: Room) => r.imdf_id === imdfId) ?? null
      setSelectedRoom(room)
      if (map && styleReadyRef.current) {
        map.setFilter(HIGHLIGHT_LAYER, ['==', ['get', 'id'], imdfId])
        zoomToImdfFeature(map, imdfId, level)
      }
    } else {
      pendingJumpRef.current = imdfId
      setPendingJumpImdfId(imdfId)
      setSelectedLevel(level)
    }
  }

  function zoomToImdfFeature(map: maplibregl.Map, imdfId: string, level: Level) {
    const feature = featuresForLevel(level).find((f) => (f.id ?? '') === imdfId)
    if (feature?.geometry?.type === 'Polygon') {
      const coords = feature.geometry.coordinates[0] as [number, number][]
      const lngs = coords.map(([lng]) => lng)
      const lats = coords.map(([, lat]) => lat)
      map.fitBounds(
        [[Math.min(...lngs), Math.min(...lats)], [Math.max(...lngs), Math.max(...lats)]],
        { padding: 100, maxZoom: 22, duration: 600 },
      )
    }
  }

  // Deep link: show the destination's storey and wait for the start. A desk leads to its room.
  useEffect(() => {
    const key = destinationDeskId ?? destinationRoomId
    if (!key || destinationHandled.current === key || levels.length === 0) return
    destinationHandled.current = key
    // The route then ends at the desk, not in the middle of its room.
    let deskEnd: { unit: string; desk: NavDesk } | null = null
    const roomId = destinationDeskId
      ? getDesk(destinationDeskId).then((desk) => {
          setTargetDeskGid(desk.global_id ?? null)
          pendingDeskRef.current = desk.global_id ?? null
          deskEnd = desk.global_id ? navDeskOf(desk.global_id, desk.name, fixtureFeatures, unitFeatures) : null
          if (!desk.room_id) {
            const level = levels.find((l: Level) => l.id === desk.level_id)
            if (level) setSelectedLevel(level)
          }
          return desk.room_id
        })
      : Promise.resolve(destinationRoomId)
    roomId
      .then((id) => (id ? getRoom(id) : null))
      .then((room) => {
        const unit = room?.imdf_id ?? deskEnd?.unit
        // The link stays in the URL when another building is picked; it only applies here.
        const level = room ? levels.find((l: Level) => l.id === room.level_id) : undefined
        if (!unit || (room && !level)) return
        if (level) setSelectedLevel(level)
        setMode('navigation')
        const end = { unit, desk: deskEnd?.desk }
        presetEndRef.current = end
        setPresetEnd(end)
      })
      .catch(() => undefined)
  }, [destinationRoomId, destinationDeskId, levels, fixtureFeatures, unitFeatures])

  // auto-select the storey people usually start from: the one with rooms closest to the ground
  // (during render, not in an effect)
  if (levels.length > 0 && !selectedLevel) {
    const withRooms = levels.filter((l: Level) =>
      unitFeatures.some((f) => f.properties['level_id'] === l.imdf_id),
    )
    const candidates = withRooms.length > 0 ? withRooms : levels
    const sorted = [...candidates].sort(
      (a, b) => Math.abs(a.ordinal) - Math.abs(b.ordinal) || a.ordinal - b.ordinal,
    )
    setSelectedLevel(sorted[0])
  }

  // ── initialize map once ──────────────────────────────────────────────────
  useEffect(() => {
    if (!mapContainer.current || mapRef.current) return

    const map = new maplibregl.Map({
      container: mapContainer.current,
      style: {
        version: 8,
        sources: {
          osm: {
            type: 'raster',
            tiles: ['https://tile.openstreetmap.org/{z}/{x}/{y}.png'],
            tileSize: 256,
            // OSM serves up to z19; deeper zooms (floor plans go to 22) overzoom the last tiles
            // instead of requesting tiles that do not exist.
            maxzoom: 19,
            attribution: '© OpenStreetMap contributors',
          },
        },
        layers: [{ id: 'osm', type: 'raster', source: 'osm' }],
      },
      center: (building.lon != null && building.lat != null)
        ? [building.lon, building.lat]
        : [11.582, 48.135],
      zoom: (building.lon != null && building.lat != null) ? 16 : 2,
    })

    map.addControl(new maplibregl.NavigationControl(), 'top-right')

    map.on('load', () => {
      // Units source
      map.addSource(SOURCE_ID, {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
        generateId: false,
      })
      map.addSource(SOURCE_OPENINGS, {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      })
      // SOURCE_LABELS and SOURCE_POI removed — labels and POI use HTML markers
      map.addSource(SOURCE_NAV, {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      })

      // Fill + lines
      map.addLayer({
        id: FILL_LAYER,
        type: 'fill',
        source: SOURCE_ID,
        paint: { 'fill-color': buildColorExpr(), 'fill-opacity': 0.75 },
      })
      map.addSource(SOURCE_ROOM_STATUS, {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      })
      map.addLayer({
        id: ROOM_STATUS_FILL,
        type: 'fill',
        source: SOURCE_ROOM_STATUS,
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        paint: { 'fill-color': statusExpr('status') as any, 'fill-opacity': 0.3 },
      })
      map.addLayer({
        id: LINE_LAYER,
        type: 'line',
        source: SOURCE_ID,
        paint: { 'line-color': '#555555', 'line-width': 1.5 },
      })

      // Door openings
      map.addLayer({
        id: OPENING_FILL,
        type: 'fill',
        source: SOURCE_OPENINGS,
        paint: { 'fill-color': '#ffffff', 'fill-opacity': 1.0 },
      })
      map.addLayer({
        id: OPENING_LINE,
        type: 'line',
        source: SOURCE_OPENINGS,
        paint: { 'line-color': '#4A90D9', 'line-width': 1, 'line-dasharray': [3, 2] },
      })

      // Furniture
      map.addSource(SOURCE_FIXTURES, {
        type: 'geojson',
        data: { type: 'FeatureCollection', features: [] },
      })
      map.addLayer({
        id: FIXTURE_FILL,
        type: 'fill',
        source: SOURCE_FIXTURES,
        paint: {
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          'fill-color': statusExpr('status') as any,
          'fill-opacity': ['match', ['get', 'status'], 'none', 0.45, 0.85],
        },
      })
      map.addLayer({
        id: FIXTURE_LINE,
        type: 'line',
        source: SOURCE_FIXTURES,
        paint: {
          'line-color': ['match', ['get', 'status'], 'none', '#6b7280', '#1f2937'],
          'line-width': ['case', ['get', 'selected'], 3, 1],
        },
      })

      // Booking highlight (blue border)
      map.addLayer({
        id: HIGHLIGHT_LAYER,
        type: 'line',
        source: SOURCE_ID,
        filter: ['==', ['get', 'id'], '__none__'],
        paint: { 'line-color': '#1D4ED8', 'line-width': 3 },
      })

      // Navigation start highlight (green border)
      map.addLayer({
        id: NAV_START_LAYER,
        type: 'line',
        source: SOURCE_ID,
        filter: ['==', ['get', 'id'], '__none__'],
        paint: { 'line-color': '#16a34a', 'line-width': 3 },
      })

      // Navigation end highlight (red border)
      map.addLayer({
        id: NAV_END_LAYER,
        type: 'line',
        source: SOURCE_ID,
        filter: ['==', ['get', 'id'], '__none__'],
        paint: { 'line-color': '#dc2626', 'line-width': 3 },
      })

      // Navigation route line
      map.addLayer({
        id: NAV_LINE_LAYER,
        type: 'line',
        source: SOURCE_NAV,
        paint: {
          'line-color': '#0ea5e9',
          'line-width': 4,
          'line-dasharray': [2, 1],
        },
      })

      // Room labels and POI are rendered as HTML markers (see apply() in the
      // level-switch effect) — no glyph server needed.

      // Show/hide label markers based on zoom: labels only readable when zoomed in
      map.on('zoom', () => {
        const show = map.getZoom() >= 18
        markersRef.current.forEach(m => {
          if (m.getElement().dataset['type'] === 'label') {
            m.getElement().style.display = show ? '' : 'none'
          }
        })
      })

      // A room or a desk picked as start / destination.
      const pickNavEnd = (unit: string, desk?: NavDesk) => {
        const preset = presetEndRef.current
        if (preset) {
          presetEndRef.current = null
          setPresetEnd(null)
          setNavSelect({ start: unit, startDesk: desk, end: preset.unit, endDesk: preset.desk })
          return
        }
        // Functional update reads the latest navSelect atomically — no stale refs
        setNavSelect((cur) => {
          if (!cur || cur.end) return { start: unit, startDesk: desk, end: null }  // (re)start
          return { ...cur, end: unit, endDesk: desk }
        })
      }

      // ── Click handler (stable — reads mode/nav state via refs) ────────────
      map.on('click', FILL_LAYER, (e) => {
        const feature = e.features?.[0]
        if (!feature) return
        // A bookable desk on top of the room takes the click (see the fixture handler below).
        if (modeRef.current === 'booking' && bookableFixtureAt(map, e.point)) return
        // ...in navigation any desk does (the fixture handler picks it with its room).
        if (modeRef.current === 'navigation' && deskFixtureAt(map, e.point, desksByGidRef.current)) return
        const imdfId = feature.properties?.['id'] as string | undefined
        if (!imdfId) return

        if (modeRef.current === 'navigation') {
          pickNavEnd(imdfId)
          return
        }

        // Booking mode
        const room = roomsRef.current.find((r) => r.imdf_id === imdfId) ?? null
        if (!room || UNBOOKABLE_CATEGORIES.has(room.category)) return
        setSelectedRoom(room)
        map.setFilter(HIGHLIGHT_LAYER, ['==', ['get', 'id'], imdfId])
      })

      map.on('click', FIXTURE_FILL, (e) => {
        if (modeRef.current === 'navigation') {
          const gid = deskFixtureAt(map, e.point, desksByGidRef.current)
          const { fixtures, units } = navFeaturesRef.current
          const end = gid ? navDeskOf(gid, desksByGidRef.current.get(gid)?.name ?? null, fixtures, units) : null
          if (end) pickNavEnd(end.unit, end.desk)
          return
        }
        if (modeRef.current !== 'booking') return
        const gid = bookableFixtureAt(map, e.point)
        const desk = gid ? desksByGidRef.current.get(gid) : undefined
        if (!desk) return
        setSelectedRoom(null)
        map.setFilter(HIGHLIGHT_LAYER, ['==', ['get', 'id'], '__none__'])
        setSelectedDesk(desk)
      })
      map.on('contextmenu', (e) => {
        if (modeRef.current !== 'booking') return
        const { clientX: x, clientY: y } = e.originalEvent
        const desk = map
          .queryRenderedFeatures(e.point, { layers: [FIXTURE_FILL] })
          .map((f) => desksByGidRef.current.get(f.properties?.['id'] as string))
          .find((d) => d && mineRef.current.has(d.id))
        if (desk) {
          e.originalEvent.preventDefault()
          setMenu({ x, y, title: desk.name, bookingId: mineRef.current.get(desk.id) as string })
          return
        }
        const unit = map.queryRenderedFeatures(e.point, { layers: [FILL_LAYER] })[0]
        const room = roomsRef.current.find((r) => r.imdf_id === unit?.properties?.['id'])
        if (room && mineRef.current.has(room.id)) {
          e.originalEvent.preventDefault()
          setMenu({ x, y, title: roomLabel(room.name, room.long_name), bookingId: mineRef.current.get(room.id) as string })
        }
      })

      map.on('mousemove', FIXTURE_FILL, (e) => {
        if (
          (modeRef.current === 'booking' && bookableFixtureAt(map, e.point)) ||
          (modeRef.current === 'navigation' && deskFixtureAt(map, e.point, desksByGidRef.current))
        ) {
          map.getCanvas().style.cursor = 'pointer'
        }
      })

      map.on('mouseenter', FILL_LAYER, (e) => {
        const cat = e.features?.[0]?.properties?.['category'] as string | undefined
        if (modeRef.current === 'navigation' || (cat && !UNBOOKABLE_CATEGORIES.has(cat))) {
          map.getCanvas().style.cursor = 'pointer'
        }
      })
      map.on('mouseleave', FILL_LAYER, () => {
        map.getCanvas().style.cursor = ''
      })

      // Style + layers are in place. Latch readiness so the level/route effects
      // re-run and draw — they must never rely on a second 'load' event (it
      // never comes) or on isStyleLoaded() (it flickers false after setData).
      styleReadyRef.current = true
      setStyleReady(true)
    })

    mapRef.current = map
    return () => {
      styleReadyRef.current = false
      setStyleReady(false)
      markersRef.current.forEach(m => m.remove())
      markersRef.current = []
      map.remove()
      mapRef.current = null
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  // ── Update sources when level changes ────────────────────────────────────
  useEffect(() => {
    const map = mapRef.current
    if (!map || !styleReady) return

    const apply = () => {
      const features = featuresForLevel(selectedLevel)
      const source = map.getSource(SOURCE_ID) as maplibregl.GeoJSONSource | undefined
      if (!source) return

      const featuresWithId = features.map((f) => {
        const imdfId = (f.id ?? '') as string
        return { ...f, properties: { ...f.properties, id: imdfId } }
      })
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      source.setData({ type: 'FeatureCollection', features: featuresWithId } as any)

      const openingSource = map.getSource(SOURCE_OPENINGS) as maplibregl.GeoJSONSource | undefined
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      openingSource?.setData({ type: 'FeatureCollection', features: openingsForLevel(selectedLevel) } as any)

      // Remove previous markers, then create fresh HTML markers for this level
      markersRef.current.forEach(m => m.remove())
      markersRef.current = []

      type DP = { coordinates: [number, number] }
      const showLabels = map.getZoom() >= 18

      for (const f of features) {
        const dp = f.properties?.['display_point'] as DP | undefined
        if (!dp?.coordinates || dp.coordinates.length < 2) continue
        const cat = f.properties?.['category'] as string | undefined
        const isPoi = cat === 'stairs' || cat === 'elevator'

        if (isPoi) {
          // POI marker: colored circle with letter
          const color = cat === 'stairs' ? '#6366f1' : '#0ea5e9'
          const label = cat === 'stairs' ? 'ST' : 'EL'
          const el = document.createElement('div')
          el.dataset['type'] = 'poi'
          el.style.cssText = `width:22px;height:22px;border-radius:50%;background:${color};border:2px solid #fff;display:flex;align-items:center;justify-content:center;color:#fff;font-size:9px;font-weight:700;font-family:system-ui,sans-serif;pointer-events:none;box-shadow:0 1px 4px rgba(0,0,0,.35);`
          el.textContent = label
          markersRef.current.push(
            new maplibregl.Marker({ element: el, anchor: 'center' })
              .setLngLat(dp.coordinates)
              .addTo(map),
          )
        } else {
          // Room name label — only visible when zoomed in
          const name = unitLabel(f)
          if (!name) continue
          const el = document.createElement('div')
          el.dataset['type'] = 'label'
          el.style.cssText = `font-size:10px;line-height:1.3;color:#1a1a1a;background:rgba(255,255,255,.85);padding:1px 4px;border-radius:3px;pointer-events:none;white-space:nowrap;font-family:system-ui,sans-serif;box-shadow:0 1px 2px rgba(0,0,0,.2);display:${showLabels ? '' : 'none'}`
          el.textContent = name
          markersRef.current.push(
            new maplibregl.Marker({ element: el, anchor: 'center' })
              .setLngLat(dp.coordinates)
              .addTo(map),
          )
        }
      }

      // Pending desk: zoom to it once its storey is drawn
      const pendingDesk = pendingDeskRef.current
      const deskFeature = pendingDesk
        ? fixtureFeatures.find(
            (f) => (f.id ?? '') === pendingDesk && f.properties['level_id'] === selectedLevel?.imdf_id,
          )
        : undefined
      if (deskFeature) {
        pendingDeskRef.current = null
        map.setFilter(HIGHLIGHT_LAYER, ['==', ['get', 'id'], '__none__'])
        fitPolygon(map, deskFeature, 150)
        return
      }

      // Pending booking jump
      const pendingId = pendingJumpRef.current
      if (pendingId) {
        map.setFilter(HIGHLIGHT_LAYER, ['==', ['get', 'id'], pendingId])
        setSelectedRoom(null)
        const targetFeature = features.find((f) => (f.id ?? '') === pendingId)
        if (targetFeature?.geometry?.type === 'Polygon') {
          const coords = targetFeature.geometry.coordinates[0] as [number, number][]
          const lngs = coords.map(([lng]) => lng)
          const lats = coords.map(([, lat]) => lat)
          map.fitBounds(
            [[Math.min(...lngs), Math.min(...lats)], [Math.max(...lngs), Math.max(...lats)]],
            { padding: 100, maxZoom: 22, duration: 600 },
          )
        }
        return
      }

      // Normal level switch
      map.setFilter(HIGHLIGHT_LAYER, ['==', ['get', 'id'], '__none__'])
      setSelectedRoom(null)

      if (features.length === 0) return
      const coords: [number, number][] = []
      features.forEach((f) => {
        if (f.geometry?.type === 'Polygon') {
          f.geometry.coordinates[0].forEach(([lng, lat]) => coords.push([lng, lat]))
        }
      })
      if (coords.length === 0 || coords[0][0] === 0) return
      const lngs = coords.map(([lng]) => lng)
      const lats = coords.map(([, lat]) => lat)
      map.fitBounds(
        [[Math.min(...lngs), Math.min(...lats)], [Math.max(...lngs), Math.max(...lats)]],
        { padding: 60, maxZoom: 22, duration: 500 },
      )
    }

    apply()
  }, [selectedLevel, featuresForLevel, openingsForLevel, fixtureFeatures, styleReady])

  // A desk's status in the window: only bookable desks have one. Without a valid window the map
  // can only say what is bookable at all.
  const deskStatus = useCallback(
    (desk: Desk | undefined): PlaceStatus | 'none' => {
      if (!desk?.is_bookable) return 'none'
      if (!window) return 'free'
      return placeStatus.desks.get(desk.id) ?? 'none'
    },
    [placeStatus, window],
  )

  // ── Rooms booked as a whole, tinted by their status ──────────────────────────
  useEffect(() => {
    const map = mapRef.current
    if (!map || !styleReady) return
    const source = map.getSource(SOURCE_ROOM_STATUS) as maplibregl.GeoJSONSource | undefined
    if (!source) return
    const byImdf = new Map(rooms.filter((r) => r.imdf_id).map((r) => [r.imdf_id as string, r]))
    const features = featuresForLevel(selectedLevel).flatMap((f) => {
      const room = byImdf.get((f.id ?? '') as string)
      const status = room && window ? placeStatus.rooms.get(room.id) : undefined
      return status ? [{ ...f, properties: { ...f.properties, status } }] : []
    })
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    source.setData({ type: 'FeatureCollection', features } as any)
  }, [rooms, placeStatus, window, selectedLevel, featuresForLevel, styleReady])

  // ── Furniture of the storey, matched to the desks by GlobalId ──────────────
  useEffect(() => {
    desksByGidRef.current = new Map(
      levelDesks.filter((d) => d.global_id).map((d) => [d.global_id as string, d]),
    )
    const map = mapRef.current
    if (!map || !styleReady) return
    const source = map.getSource(SOURCE_FIXTURES) as maplibregl.GeoJSONSource | undefined
    if (!source) return
    const levelImdf = selectedLevel?.imdf_id
    const features = levelImdf
      ? fixtureFeatures
          .filter((f) => f.properties['level_id'] === levelImdf)
          .map((f) => {
            const id = (f.id ?? '') as string
            return {
              ...f,
              properties: {
                ...f.properties,
                id,
                status: deskStatus(desksByGidRef.current.get(id)),
                selected:
                  selectedDesk?.global_id === id ||
                  targetDeskGid === id ||
                  (mode === 'navigation' && (navSelect?.startDesk?.gid === id || navSelect?.endDesk?.gid === id)),
              },
            }
          })
      : []
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    source.setData({ type: 'FeatureCollection', features } as any)
  }, [fixtureFeatures, levelDesks, selectedLevel, selectedDesk, targetDeskGid, styleReady, deskStatus, mode, navSelect])

  // Another storey drops the picked desk (during render, not in an effect).
  const [deskLevel, setDeskLevel] = useState(selectedLevel)
  if (deskLevel !== selectedLevel) {
    setDeskLevel(selectedLevel)
    setSelectedDesk(null)
  }

  // The room or desk picked on the map becomes the shell's selection (viewers follow it).
  const pickedNode = selectedDesk?.graph_node_id ?? selectedRoom?.graph_node_id ?? null
  const onSelectNodeRef = useRef(onSelectNode)
  useEffect(() => {
    onSelectNodeRef.current = onSelectNode
  }, [onSelectNode])
  useEffect(() => {
    if (pickedNode) onSelectNodeRef.current?.(pickedNode)
  }, [pickedNode])

  // Opens room panel after level switch (pending jump), during render, not in an effect.
  const pendingJumpRoom = pendingJumpImdfId ? rooms.find((r: Room) => r.imdf_id === pendingJumpImdfId) : undefined
  if (pendingJumpRoom) {
    setPendingJumpImdfId(null)
    setSelectedRoom(pendingJumpRoom)
  }
  useEffect(() => {
    if (!pendingJumpImdfId) pendingJumpRef.current = null
  }, [pendingJumpImdfId])

  function clearSelection() {
    setSelectedRoom(null)
    const map = mapRef.current
    if (map && styleReadyRef.current) map.setFilter(HIGHLIGHT_LAYER, ['==', ['get', 'id'], '__none__'])
  }

  // ── Nav panel helpers ────────────────────────────────────────────────────
  function navRoomName(imdfId: string | null): string {
    if (!imdfId) return ''
    const f = unitFeatures.find((u) => (u.id ?? '') === imdfId)
    if (!f) return '…'
    // A room without number and name (often a corridor) by its kind, never by its id.
    return unitLabel(f) || categoryLabel(f.properties['category'] as string | undefined)
  }

  /** A route endpoint: the room, or the desk in it. */
  function navPlaceName(unit: string, desk?: NavDesk): string {
    return desk ? `${desk.name} (${navRoomName(unit)})` : navRoomName(unit)
  }

  // Open from the start: the steps per storey are what the route says.
  const [pathExpanded, setPathExpanded] = useState(true)

  const pathLevelCount = useMemo(() => {
    if (!navPath) return 0
    return new Set(navPath.map((id) => navGraph.levelOf.get(id)).filter(Boolean)).size
  }, [navPath, navGraph])

  // Full path as ordered list of { name, levelLabel } for the expandable panel
  const pathDetails = useMemo(() => {
    if (!navPath) return []
    return navPath.map((id, i) => {
      const feature = unitFeatures.find((f) => (f.id ?? '') === id)
      const room = feature
        ? unitLabel(feature) || categoryLabel(feature.properties['category'] as string | undefined)
        : 'Raum'
      const desk = i === 0 ? navSelect?.startDesk : i === navPath.length - 1 ? navSelect?.endDesk : undefined
      const name = desk ? `${desk.name} (${room})` : room
      const levelImdfId = navGraph.levelOf.get(id) ?? null
      const level = levelImdfId ? levels.find((l: Level) => l.imdf_id === levelImdfId) ?? null : null
      return { id, index: i, name, level, levelImdfId }
    })
  }, [navPath, unitFeatures, navGraph, levels, navSelect])
  // The route storey by storey; a storey's heading shows that part of the route on the map.
  const legs = useMemo(() => routeLegs(pathDetails), [pathDetails])

  // ── Render ───────────────────────────────────────────────────────────────
  return (
    <div className="relative flex-1 flex overflow-hidden">
      {/* Left panel */}
      <div className="absolute left-4 top-4 z-10 bg-white rounded-xl shadow-lg p-3 w-56 max-h-[80vh] overflow-y-auto">

        {/* Mode toggle */}
        <div
          role="radiogroup"
          aria-label="Modus"
          className="flex rounded-lg overflow-hidden border border-gray-200 mb-2 text-xs font-medium"
        >
          <button
            role="radio"
            aria-checked={mode === 'booking'}
            className={`flex-1 py-1.5 transition-colors ${mode === 'booking' ? 'bg-primary text-white' : 'text-gray-600 hover:bg-gray-50'}`}
            onClick={() => switchMode('booking')}
          >
            Buchen
          </button>
          <button
            role="radio"
            aria-checked={mode === 'navigation'}
            className={`flex-1 py-1.5 transition-colors ${mode === 'navigation' ? 'bg-primary text-white' : 'text-gray-600 hover:bg-gray-50'}`}
            onClick={() => switchMode('navigation')}
          >
            Wegführung
          </button>
        </div>
        <p className="mb-3 text-xs text-gray-600">
          {mode === 'booking'
            ? 'Grüne Arbeitsplätze und Räume sind frei – anklicken zum Buchen.'
            : 'Start und Ziel anklicken, auch auf verschiedenen Geschossen. Der Weg führt durch Türen und über Treppen.'}
        </p>

        <LevelSwitcher levels={levels} selected={selectedLevel} onChange={setSelectedLevel} />

        {mode === 'booking' && (
          <div className="mt-2 space-y-1 border-t border-gray-100 pt-2 text-xs text-gray-600">
            {window ? (
              <>
                <Legend color={STATUS_COLOR.free} label="Frei – anklicken zum Buchen" />
                <Legend color={STATUS_COLOR.busy} label="Belegt" />
                <Legend color={STATUS_COLOR.mine} label="Von dir gebucht" />
              </>
            ) : (
              <Legend color={STATUS_COLOR.free} label="Buchbarer Arbeitsplatz" />
            )}
            {fixtureFeatures.length > 0 && <Legend color={STATUS_COLOR.none} label="Möbel, nicht buchbar" faded />}
          </div>
        )}

        {mode === 'booking' && (
          <BuildingBookingsPanel
            bookings={bookings}
            onJumpToRoom={jumpToBooking}
            onCancel={(booking) => askCancel(booking.id)}
            onContextMenu={(booking, x, y) =>
              setMenu({
                x,
                y,
                title: booking.title || booking.desk_name || booking.room_name || 'Buchung',
                bookingId: booking.id,
                booking,
              })
            }
          />
        )}

        {mode === 'navigation' && (
          <div className="mt-2 space-y-2 text-sm">
            {/* Start */}
            <div className={`rounded-lg p-2 border-2 ${navStartId ? 'border-green-500 bg-green-50' : 'border-dashed border-gray-300'}`}>
              <div className="text-[10px] font-semibold uppercase tracking-wide text-gray-500 mb-0.5">Start</div>
              {navStartId
                ? <div className="font-medium text-green-800 line-clamp-2 break-words">{navPlaceName(navStartId, navSelect?.startDesk)}</div>
                : <div className="text-gray-500 italic">
                    {presetEnd ? 'Wo bist du? Geschoss wählen und Raum anklicken, z. B. den Eingang.' : 'Raum oder Arbeitsplatz anklicken'}
                  </div>
              }
            </div>

            {/* End */}
            <div className={`rounded-lg p-2 border-2 ${navEndId ? 'border-red-500 bg-red-50' : 'border-dashed border-gray-300'}`}>
              <div className="text-[10px] font-semibold uppercase tracking-wide text-gray-500 mb-0.5">Ziel</div>
              {navEndId || presetEnd
                ? <div className="font-medium text-red-800 line-clamp-2 break-words">
                    {navEndId ? navPlaceName(navEndId, navSelect?.endDesk) : navPlaceName(presetEnd!.unit, presetEnd!.desk)}
                  </div>
                : <div className="text-gray-500 italic">
                    {navStartId ? 'Ziel anklicken – bei Bedarf erst das Geschoss wechseln' : 'Erst den Start wählen'}
                  </div>
              }
            </div>

            {/* Route: storey by storey; a storey's heading shows that part on the map */}
            {navPath && (
              <div className="rounded-lg bg-primary/5 border border-primary/20 text-xs overflow-hidden">
                <button
                  onClick={() => setPathExpanded(e => !e)}
                  aria-expanded={pathExpanded}
                  className="w-full flex items-center justify-between px-2 py-1.5 text-primary hover:bg-primary/10 transition-colors"
                >
                  <span className="font-medium">
                    Weg: {count(navPath.length, 'Raum', 'Räume')}
                    {pathLevelCount > 1 && <span className="ml-1">· {pathLevelCount} Geschosse</span>}
                  </span>
                  <span className="text-primary/60 text-[10px]">{pathExpanded ? '▲' : '▼'}</span>
                </button>
                {pathExpanded && (
                  <ol className="border-t border-primary/20 max-h-64 overflow-y-auto">
                    {legs.map((leg, legIdx) => {
                      const level = leg.steps[0].level
                      const shown = !!level && level.id === selectedLevel?.id
                      return (
                        <li key={`${legIdx}-${leg.levelImdfId ?? ''}`}>
                          <button
                            type="button"
                            disabled={!level || shown}
                            onClick={() => level && setSelectedLevel(level)}
                            className={`flex w-full items-center justify-between gap-2 px-2 py-1 text-left font-semibold ${
                              shown ? 'bg-primary text-white' : 'bg-primary/15 text-primary hover:bg-primary/25'
                            }`}
                          >
                            <span className="truncate">
                              {legs.length > 1 && `${legIdx + 1}. `}
                              {level ? levelLabel(level) : 'Geschoss'}
                            </span>
                            {legs.length > 1 && (
                              <span className="shrink-0 text-[10px] font-normal">{shown ? 'angezeigt' : 'anzeigen'}</span>
                            )}
                          </button>
                          {leg.steps.map((room) => {
                            const isFirst = room.index === 0
                            const isLast = room.index === pathDetails.length - 1
                            return (
                              <div
                                key={room.id}
                                className={`flex items-center gap-1.5 px-2 py-1 border-b border-primary/10 last:border-0 ${isFirst || isLast ? 'bg-primary/10' : ''}`}
                              >
                                <span className={`truncate leading-tight ${isFirst ? 'text-green-700 font-semibold' : isLast ? 'text-red-700 font-semibold' : 'text-primary'}`}>
                                  {isFirst ? '▶ ' : isLast ? '◆ ' : '· '}
                                  {room.name}
                                </span>
                              </div>
                            )
                          })}
                        </li>
                      )
                    })}
                  </ol>
                )}
              </div>
            )}
            {navNoPath && (
              <div className="rounded-lg bg-red-50 border border-red-200 p-2 text-red-700 text-xs">
                Kein Weg gefunden. Im Modell fehlt zwischen diesen Räumen eine Verbindung über Türen oder Treppen.
              </div>
            )}

            {/* Clear */}
            {(navStartId || navEndId || presetEnd) && (
              <button
                onClick={clearNav}
                className="w-full text-xs text-gray-500 hover:text-gray-800 py-1 border border-gray-200 rounded-lg hover:bg-gray-50 transition-colors"
              >
                Auswahl zurücksetzen
              </button>
            )}
          </div>
        )}

        <p className="mt-3 border-t border-gray-100 pt-2 text-[11px] leading-snug text-gray-500">
          Grundriss aus dem IFC-Modell, Räume und Arbeitsplätze aus dem gaeco-Gebäudegraph.
        </p>
      </div>

      <div ref={mapContainer} className="flex-1" />

      {confirmCancel && (
        <div className="absolute bottom-6 left-1/2 z-20 w-[min(36rem,calc(100%-2rem))] -translate-x-1/2 shadow-lg">
          <ConfirmBar
            text={confirmCancel.text}
            action="Stornieren"
            busyLabel="Wird storniert…"
            busy={cancelling}
            onConfirm={() => void cancel(confirmCancel.bookingId)}
            onCancel={() => setConfirmCancel(null)}
          />
        </div>
      )}

      {menu && (
        <ContextMenu
          x={menu.x}
          y={menu.y}
          title={menu.title}
          onClose={closeMenu}
          items={[
            ...(menu.booking
              ? [{ label: 'Auf Karte zeigen', onSelect: () => jumpToBooking(menu.booking as Booking) }]
              : []),
            { label: 'Buchung stornieren', danger: true, onSelect: () => askCancel(menu.bookingId, menu.title) },
          ]}
        />
      )}

      {mode === 'booking' && selectedDesk && (
        <BookingModal
          room={rooms.find((r: Room) => r.id === selectedDesk.room_id) ?? null}
          building={building}
          level={selectedLevel}
          desk={selectedDesk}
          initialStart={window?.start}
          initialEnd={window?.end}
          origin={{ nodeId: selectedDesk.graph_node_id, globalId: selectedDesk.global_id }}
          onClose={() => setSelectedDesk(null)}
        />
      )}

      {mode === 'booking' && selectedRoom && (
        <div className="absolute right-0 top-0 h-full w-full max-w-80 bg-white shadow-xl p-5 overflow-y-auto z-10">
          <RoomPanel
            room={selectedRoom}
            building={building}
            level={selectedLevel}
            window={window}
            status={placeStatus.rooms.get(selectedRoom.id)}
            deskStatus={(id) => placeStatus.desks.get(id)}
            onClose={clearSelection}
          />
        </div>
      )}
    </div>
  )
}

function Legend({ color, label, faded }: { color: string; label: string; faded?: boolean }) {
  return (
    <div className="flex items-center gap-2">
      <span
        className="inline-block h-3 w-3 rounded-xs border border-gray-700/40"
        style={{ background: color, opacity: faded ? 0.5 : 0.85 }}
      />
      {label}
    </div>
  )
}
