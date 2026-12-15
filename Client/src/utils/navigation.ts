// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

/**
 * Navigation graph and polygon-aware path rendering for IMDF indoor maps.
 *
 * Door assignment strategy (most-to-least reliable):
 *   1. "through" property on relationship features — direct IMDF reference.
 *   2. Boundary-distance: opening closest to BOTH room polygon boundaries.
 *      A door on the shared wall has near-zero distance to each room's edge.
 *      This is far more reliable than midpoint-proximity because it is
 *      independent of room centroid positions.
 *
 * Routing works in a local metric frame (equirectangular around the building):
 *   - Inside a room the shortest path is found on a visibility graph whose
 *     waypoints are the room's reflex (inner) corners, pushed CLEARANCE metres
 *     into the room. Door points are pushed inward the same way, so the line
 *     crosses doors perpendicularly and never hugs or cuts through walls.
 *   - findPath runs Dijkstra over (room, entry door) states weighted by these
 *     in-room walking distances — not by centroid-to-centroid distance.
 */

import { GeoJSONFeature } from '../types'

export type Coord = [number, number]

interface RoomGeom {
  /** Closed outer ring in local metres. */
  ring: Coord[]
  /** Reflex corners pushed into the interior — the only places a shortest path bends. */
  corners: Coord[]
}

export interface NavGraph {
  adjacency: Map<string, string[]>
  positions: Map<string, [number, number]>
  levelOf: Map<string, string>
  /** Door centroid per directed edge — key: "unitA_id|unitB_id" */
  edgeOpening: Map<string, [number, number]>
  /** WGS84 ↔ local metres */
  proj: Proj
  rooms: Map<string, RoomGeom>
}

/** Distance kept from walls and corners (m). */
const CLEARANCE = 0.4
/** Extra cost for changing level via stairs/elevator (m). */
const LEVEL_CHANGE_COST = 10

// ── Local projection ──────────────────────────────────────────────────────────

interface Proj { lon0: number; lat0: number; kx: number; ky: number }

function makeProj(lon0: number, lat0: number): Proj {
  return { lon0, lat0, kx: 111_320 * Math.cos(lat0 * Math.PI / 180), ky: 110_574 }
}
const toLocal = (p: Coord, pr: Proj): Coord => [(p[0] - pr.lon0) * pr.kx, (p[1] - pr.lat0) * pr.ky]
const toWgs   = (p: Coord, pr: Proj): Coord => [p[0] / pr.kx + pr.lon0, p[1] / pr.ky + pr.lat0]

// ── Geometry primitives ───────────────────────────────────────────────────────

const dist = (a: Coord, b: Coord) => Math.hypot(b[0] - a[0], b[1] - a[1])

function polygonCentroid(ring: Coord[]): Coord {
  const n = ring.length - 1
  let x = 0, y = 0
  for (let i = 0; i < n; i++) { x += ring[i][0]; y += ring[i][1] }
  return [x / n, y / n]
}

function featureCentroid(f: GeoJSONFeature): Coord | null {
  if (f.geometry?.type === 'Polygon') {
    const ring = f.geometry.coordinates[0] as Coord[] | undefined
    if (ring && ring.length >= 3) return polygonCentroid(ring)
  }
  type DP = { coordinates: Coord }
  const dp = f.properties['display_point'] as DP | undefined
  if (dp?.coordinates && dp.coordinates.length >= 2) return dp.coordinates
  return null
}

function closeRing(ring: Coord[]): Coord[] {
  const [f, l] = [ring[0], ring[ring.length - 1]]
  return f[0] === l[0] && f[1] === l[1] ? ring : [...ring, f]
}

function signedArea(ring: Coord[]): number {
  let a = 0
  for (let i = 0; i < ring.length - 1; i++)
    a += ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1]
  return a / 2
}

function cross(o: Coord, a: Coord, b: Coord): number {
  return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
}

function segmentsIntersect(p1: Coord, p2: Coord, p3: Coord, p4: Coord): boolean {
  const d1 = cross(p3, p4, p1), d2 = cross(p3, p4, p2)
  const d3 = cross(p1, p2, p3), d4 = cross(p1, p2, p4)
  return ((d1 > 0 && d2 < 0) || (d1 < 0 && d2 > 0)) &&
         ((d3 > 0 && d4 < 0) || (d3 < 0 && d4 > 0))
}

function pointInPolygon(p: Coord, ring: Coord[]): boolean {
  let inside = false
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const [xi, yi] = ring[i], [xj, yj] = ring[j]
    if ((yi > p[1]) !== (yj > p[1]) &&
        p[0] < (xj - xi) * (p[1] - yi) / (yj - yi) + xi)
      inside = !inside
  }
  return inside
}

/**
 * Segment a→b stays inside the ring. Endpoints are expected to lie strictly
 * inside (see insetInto), so a proper-crossing test plus interior samples is
 * robust — no degenerate touching cases on the boundary.
 */
function segmentInsidePolygon(a: Coord, b: Coord, ring: Coord[]): boolean {
  for (let i = 0; i < ring.length - 1; i++) {
    if (segmentsIntersect(a, b, ring[i], ring[i + 1])) return false
  }
  for (const t of [0.25, 0.5, 0.75]) {
    if (!pointInPolygon([a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])], ring)) return false
  }
  return true
}

/** Nearest point on segment [a,b] to p. */
function projectOnSegment(p: Coord, a: Coord, b: Coord): Coord {
  const dx = b[0] - a[0], dy = b[1] - a[1]
  const len2 = dx * dx + dy * dy
  if (len2 === 0) return [a[0], a[1]]
  const t = Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / len2))
  return [a[0] + t * dx, a[1] + t * dy]
}

/** Minimum distance from point p to the polygon ring boundary. */
function distToRing(p: Coord, ring: Coord[]): number {
  let best = Infinity
  for (let i = 0; i < ring.length - 1; i++) {
    best = Math.min(best, dist(p, projectOnSegment(p, ring[i], ring[i + 1])))
  }
  return best
}

/** Unit normal of edge a→b pointing into the polygon interior. */
function inwardNormal(a: Coord, b: Coord, ccw: boolean): Coord {
  const len = dist(a, b) || 1
  const dx = (b[0] - a[0]) / len, dy = (b[1] - a[1]) / len
  return ccw ? [-dy, dx] : [dy, -dx]
}

/**
 * Reflex corners pushed CLEARANCE into the room. A shortest path inside a
 * simple polygon only ever bends at reflex vertices, so these suffice as
 * visibility-graph waypoints.
 */
function cornerWaypoints(ring: Coord[]): Coord[] {
  const n = ring.length - 1
  const ccw = signedArea(ring) > 0
  const out: Coord[] = []
  for (let i = 0; i < n; i++) {
    const prev = ring[(i - 1 + n) % n], v = ring[i], next = ring[(i + 1) % n]
    const turn = cross(prev, v, next)
    if (ccw ? turn >= 0 : turn <= 0) continue  // convex or collinear
    const n1 = inwardNormal(prev, v, ccw), n2 = inwardNormal(v, next, ccw)
    const bx = n1[0] + n2[0], by = n1[1] + n2[1]
    const bl = Math.hypot(bx, by)
    if (bl < 1e-9) continue
    const bis: Coord = [bx / bl, by / bl]
    // Offset so the point is CLEARANCE away from both adjacent walls
    const k = CLEARANCE / Math.max(0.3, bis[0] * n1[0] + bis[1] * n1[1])
    for (const f of [1, 0.5, 0.25]) {
      const p: Coord = [v[0] + bis[0] * k * f, v[1] + bis[1] * k * f]
      if (pointInPolygon(p, ring)) { out.push(p); break }
    }
  }
  return out
}

/**
 * Move p (a door centroid in the wall gap, or any point near the boundary)
 * to a point strictly inside the ring, CLEARANCE away from the nearest wall.
 */
function insetInto(p: Coord, ring: Coord[]): Coord {
  if (pointInPolygon(p, ring) && distToRing(p, ring) >= CLEARANCE) return p
  const ccw = signedArea(ring) > 0
  let best: Coord = ring[0], bestD = Infinity, bestI = 0
  for (let i = 0; i < ring.length - 1; i++) {
    const q = projectOnSegment(p, ring[i], ring[i + 1])
    const d = dist(p, q)
    if (d < bestD) { bestD = d; best = q; bestI = i }
  }
  const nrm = inwardNormal(ring[bestI], ring[bestI + 1], ccw)
  for (const f of [1, 0.5, 0.25, 0.05]) {
    const c: Coord = [best[0] + nrm[0] * CLEARANCE * f, best[1] + nrm[1] * CLEARANCE * f]
    if (pointInPolygon(c, ring)) return c
  }
  return pointInPolygon(p, ring) ? p : best
}

/** Shortest path a→b inside the ring over the visibility graph {a, b, corners}. */
function shortestInRoom(a: Coord, b: Coord, room: RoomGeom): Coord[] {
  const { ring, corners } = room
  if (segmentInsidePolygon(a, b, ring)) return [a, b]

  const nodes: Coord[] = [a, b, ...corners]
  const n = nodes.length
  const d = new Array<number>(n).fill(Infinity)
  const prev = new Array<number>(n).fill(-1)
  const done = new Array<boolean>(n).fill(false)
  d[0] = 0
  for (;;) {
    let u = -1
    for (let i = 0; i < n; i++) if (!done[i] && d[i] < Infinity && (u < 0 || d[i] < d[u])) u = i
    if (u < 0 || u === 1) break
    done[u] = true
    for (let v = 0; v < n; v++) {
      if (done[v] || v === u) continue
      const alt = d[u] + dist(nodes[u], nodes[v])
      if (alt < d[v] && segmentInsidePolygon(nodes[u], nodes[v], ring)) { d[v] = alt; prev[v] = u }
    }
  }
  if (prev[1] < 0) return [a, b]  // degenerate geometry — fall back to straight line

  const path: Coord[] = []
  for (let c = 1; c >= 0; c = prev[c]) path.unshift(nodes[c])
  return path
}

/**
 * Walking route from `from` to `to` through one room (local metres).
 * Includes both original endpoints so consecutive rooms join at the door.
 */
function routeThroughRoom(from: Coord, to: Coord, room: RoomGeom): Coord[] {
  const a = insetInto(from, room.ring)
  const b = insetInto(to, room.ring)
  const pts = [from, ...shortestInRoom(a, b, room), to]
  return pts.filter((p, i) => i === 0 || dist(p, pts[i - 1]) > 1e-3)
}

function pathLength(pts: Coord[]): number {
  let l = 0
  for (let i = 1; i < pts.length; i++) l += dist(pts[i - 1], pts[i])
  return l
}

// ── Nav graph ─────────────────────────────────────────────────────────────────

export function buildNavGraph(
  unitFeatures: GeoJSONFeature[],
  relationshipFeatures: GeoJSONFeature[],
  openingFeatures: GeoJSONFeature[] = [],
): NavGraph {
  const adjacency = new Map<string, string[]>()
  const positions = new Map<string, Coord>()
  const levelOf   = new Map<string, string>()

  // Build polygon lookup for boundary-distance door assignment
  const unitPolygons = new Map<string, Coord[]>()

  for (const f of unitFeatures) {
    const id = (f.id ?? '') as string
    if (!id) continue
    adjacency.set(id, [])
    type DP = { coordinates: Coord }
    const dp = f.properties['display_point'] as DP | undefined
    if (dp && dp.coordinates && dp.coordinates.length >= 2) positions.set(id, dp.coordinates)
    const lid = f.properties['level_id'] as string | undefined
    if (lid) levelOf.set(id, lid)
    if (f.geometry?.type === 'Polygon') {
      const ring = f.geometry.coordinates[0] as Coord[] | undefined
      if (ring && ring.length >= 3) unitPolygons.set(id, ring)
    }
  }

  // Opening ID → centroid (for "through" property lookups)
  const openingById = new Map<string, Coord>()
  for (const f of openingFeatures) {
    const id = (f.id ?? '') as string
    if (!id) continue
    const pos = featureCentroid(f)
    if (pos) openingById.set(id, pos)
  }

  const edgeOpening = new Map<string, Coord>()

  // Strategy 1: use "through" property on relationship features — IMDF can
  // directly reference which opening a traversal passes through.
  for (const f of relationshipFeatures) {
    type Ref = Record<string, string>
    const origin = (f.properties['origin'] as Ref | undefined)?.id
    const dest   = (f.properties['destination'] as Ref | undefined)?.id
    if (!origin || !dest || origin === dest) continue
    if (!adjacency.has(origin) || !adjacency.has(dest)) continue
    adjacency.get(origin)!.push(dest)
    adjacency.get(dest)!.push(origin)

    const through = (f.properties['through'] as Ref | undefined)?.id
    if (through) {
      const pos = openingById.get(through)
      if (pos) {
        edgeOpening.set(`${origin}|${dest}`, pos)
        edgeOpening.set(`${dest}|${origin}`, pos)
      }
    }
  }

  // Strategy 2: boundary-distance matching for edges without a direct reference.
  // Score = distToRing(opening, roomA) + distToRing(opening, roomB).
  // A door on the shared wall scores near 0 for both rooms; openings belonging
  // to other room pairs score much higher.
  const edgeBestScore = new Map<string, number>()

  for (const f of openingFeatures) {
    const pos = featureCentroid(f)
    if (!pos) continue
    // Level guard: all floors share the same WGS84 footprint — without this,
    // openings from upper floors would be matched to ground-floor room pairs.
    const openingLevel = f.properties['level_id'] as string | undefined
    if (!openingLevel) continue

    for (const [aId, neighbors] of adjacency) {
      if (levelOf.get(aId) !== openingLevel) continue
      const ringA = unitPolygons.get(aId)
      if (!ringA) continue

      for (const bId of neighbors) {
        if (bId <= aId) continue
        if (levelOf.get(bId) !== openingLevel) continue

        const key = `${aId}|${bId}`
        if (edgeOpening.has(key)) continue  // already set via "through"

        const ringB = unitPolygons.get(bId)
        if (!ringB) continue

        const score = distToRing(pos, ringA) + distToRing(pos, ringB)
        if (score < (edgeBestScore.get(key) ?? Infinity)) {
          edgeBestScore.set(key, score)
          edgeOpening.set(key, pos)
          edgeOpening.set(`${bId}|${aId}`, pos)
        }
      }
    }
  }

  // Local metric frame + per-room routing geometry
  const anyPos = positions.values().next().value ?? unitPolygons.values().next().value?.[0] ?? [0, 0]
  const proj = makeProj(anyPos[0], anyPos[1])
  const rooms = new Map<string, RoomGeom>()
  for (const [id, wgsRing] of unitPolygons) {
    const ring = closeRing(wgsRing.map(p => toLocal(p, proj)))
    if (ring.length < 4) continue
    rooms.set(id, { ring, corners: cornerWaypoints(ring) })
  }

  return { adjacency, positions, levelOf, edgeOpening, proj, rooms }
}

/** Room position in local metres (display point, else polygon centroid). */
function roomPos(graph: NavGraph, id: string): Coord | null {
  const p = graph.positions.get(id)
  if (p) return toLocal(p, graph.proj)
  const r = graph.rooms.get(id)
  return r ? polygonCentroid(r.ring) : null
}

/** Walking distance from a to b inside a room (straight line if geometry is unknown). */
function legCost(graph: NavGraph, roomId: string, a: Coord, b: Coord): number {
  const room = graph.rooms.get(roomId)
  return room ? pathLength(routeThroughRoom(a, b, room)) : dist(a, b)
}

/**
 * Dijkstra over (room, entered-from) states. The cost of traversing a room
 * depends on which door you came in through, so rooms alone are not enough
 * as graph nodes. Returns the sequence of unit IDs.
 */
export function findPath(
  graph: NavGraph,
  startId: string,
  endId: string,
): string[] | null {
  if (!graph.adjacency.has(startId) || !graph.adjacency.has(endId)) return null
  if (startId === endId) return [startId]
  const startPos = roomPos(graph, startId)
  const endPos = roomPos(graph, endId)
  if (!startPos || !endPos) return null

  type State = { room: string; at: Coord }
  const states = new Map<string, State>()
  const cost = new Map<string, number>()
  const prev = new Map<string, string>()
  const done = new Set<string>()
  const queue: [number, string][] = []

  const startKey = `${startId}|`
  states.set(startKey, { room: startId, at: startPos })
  cost.set(startKey, 0)
  queue.push([0, startKey])

  let bestKey: string | null = null
  let bestCost = Infinity

  while (queue.length > 0) {
    queue.sort((a, b) => a[0] - b[0])
    const [c, key] = queue.shift()!
    if (c >= bestCost) break
    if (done.has(key)) continue
    done.add(key)
    const { room, at } = states.get(key)!

    if (room === endId) {
      const total = c + legCost(graph, room, at, endPos)
      if (total < bestCost) { bestCost = total; bestKey = key }
      continue
    }

    for (const next of graph.adjacency.get(room) ?? []) {
      if (next === room) continue
      const nextKey = `${next}|${room}`
      if (done.has(nextKey)) continue

      const sameLevel = graph.levelOf.get(room) === graph.levelOf.get(next)
      const door = sameLevel ? graph.edgeOpening.get(`${room}|${next}`) : undefined
      let step: number, nextAt: Coord
      if (door) {
        nextAt = toLocal(door, graph.proj)
        step = legCost(graph, room, at, nextAt)
      } else {
        // No known opening (or level change): walk to room centre, then across
        const here = roomPos(graph, room) ?? at
        nextAt = roomPos(graph, next) ?? here
        step = legCost(graph, room, at, here) +
               (sameLevel ? dist(here, nextAt) : LEVEL_CHANGE_COST)
      }

      const alt = c + step
      if (alt < (cost.get(nextKey) ?? Infinity)) {
        cost.set(nextKey, alt)
        prev.set(nextKey, key)
        states.set(nextKey, { room: next, at: nextAt })
        queue.push([alt, nextKey])
      }
    }
  }

  if (!bestKey) return null
  const path: string[] = []
  for (let k: string | undefined = bestKey; k !== undefined; k = prev.get(k)) {
    path.unshift(states.get(k)!.room)
  }
  return path[0] === startId ? path : null
}

function nearestOpening(openings: Coord[], posA: Coord, posB: Coord): Coord | null {
  const direct = dist(posA, posB)
  let best: Coord | null = null, bestScore = Infinity
  for (const op of openings) {
    const score = dist(op, posA) + dist(op, posB)
    if (score <= direct * 1.5 && score < bestScore) { bestScore = score; best = op }
  }
  return best
}

/**
 * Convert a path (unit IDs) to WGS84 LineString coordinates for a given level.
 * Each room is traversed with routeThroughRoom — the same routing findPath
 * used for its costs, so the drawn line matches the chosen route.
 */
/** The unit of a storey a point lies in - e.g. the room a desk stands in. */
export function unitAt(units: GeoJSONFeature[], point: Coord, levelImdfId: string): string | null {
  const unit = units.find(
    (f) =>
      f.properties['level_id'] === levelImdfId &&
      f.geometry?.type === 'Polygon' &&
      pointInPolygon(point, f.geometry.coordinates[0] as Coord[]),
  )
  return unit ? ((unit.id ?? null) as string | null) : null
}

export function buildPathCoords(
  path: string[],
  graph: NavGraph,
  openingFeatures: GeoJSONFeature[],
  levelImdfId: string,
  // A desk as start or destination: the route begins / ends there instead of the room's centre.
  endpoints: { start?: Coord | null; end?: Coord | null } = {},
): Coord[] {
  type Node = { id: string; pathIdx: number; pos: Coord }
  const nodes: Node[] = path.flatMap((id, pathIdx) => {
    if (graph.levelOf.get(id) !== levelImdfId) return []
    const pos = graph.positions.get(id)
    return pos ? [{ id, pathIdx, pos }] : []
  })

  if (nodes.length === 0) return []
  const startAt = (node: Node) => (node.pathIdx === 0 && endpoints.start) || node.pos
  const endAt = (node: Node) => (node.pathIdx === path.length - 1 && endpoints.end) || node.pos
  if (nodes.length === 1) {
    const [node] = nodes
    const [from, to] = [startAt(node), endAt(node)]
    if (dist(from, to) < 1e-10) return [from]
    const room = graph.rooms.get(node.id)
    return room
      ? routeThroughRoom(toLocal(from, graph.proj), toLocal(to, graph.proj), room).map((p) =>
          toWgs(p, graph.proj),
        )
      : [from, to]
  }

  const levelOpenings: Coord[] = openingFeatures
    .filter(f => (f.properties['level_id'] as string) === levelImdfId)
    .flatMap(f => { const p = featureCentroid(f); return p ? [p] : [] })

  const doors: (Coord | null)[] = nodes.slice(0, -1).map((a, i) => {
    const b = nodes[i + 1]
    if (b.pathIdx !== a.pathIdx + 1) return null
    return graph.edgeOpening.get(`${a.id}|${b.id}`) ??
           nearestOpening(levelOpenings, a.pos, b.pos)
  })

  const coords: Coord[] = []

  for (let i = 0; i < nodes.length; i++) {
    const node    = nodes[i]
    const doorIn  = i > 0               ? doors[i - 1] : null
    const doorOut = i < nodes.length - 1 ? doors[i]    : null
    const isFirst = i === 0

    const entry: Coord = isFirst ? startAt(node) : (doorIn ?? node.pos)
    const exit:  Coord = doorOut ?? endAt(node)

    let waypoints: Coord[]
    if (dist(entry, exit) < 1e-10) {
      waypoints = isFirst ? [entry] : []
    } else {
      const room = graph.rooms.get(node.id)
      waypoints = room
        ? routeThroughRoom(toLocal(entry, graph.proj), toLocal(exit, graph.proj), room)
            .map(p => toWgs(p, graph.proj))
        : [entry, node.pos, exit]
      // Keep exact endpoints (avoid float drift at shared doors)
      waypoints[0] = entry
      waypoints[waypoints.length - 1] = exit
    }

    const startIdx = isFirst ? 0 : 1
    for (let j = startIdx; j < waypoints.length; j++) coords.push(waypoints[j])
  }

  return coords
}

/** One storey of a route: the rooms walked through on it, in order. */
export type RouteLeg<T> = { levelImdfId: string | null; steps: T[] }

/**
 * Splits a route into its storeys, so it reads "Ebene 0: … → Treppe, Ebene 1: Treppe → …".
 * A storey the route returns to later is a leg of its own.
 */
export function routeLegs<T extends { levelImdfId: string | null }>(steps: T[]): RouteLeg<T>[] {
  const legs: RouteLeg<T>[] = []
  for (const step of steps) {
    const last = legs[legs.length - 1]
    if (last && last.levelImdfId === step.levelImdfId) last.steps.push(step)
    else legs.push({ levelImdfId: step.levelImdfId, steps: [step] })
  }
  return legs
}
