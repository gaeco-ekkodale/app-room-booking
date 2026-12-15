// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { describe, expect, it } from 'vitest'
import type { GeoJSONFeature } from '../types'
import { buildNavGraph, buildPathCoords, findPath, routeLegs } from './navigation'

type Coord = [number, number]

function unit(id: string, x: number, level = 'L0'): GeoJSONFeature {
  const ring: Coord[] = [[x, 0], [x + 1, 0], [x + 1, 1], [x, 1], [x, 0]]
  return {
    type: 'Feature',
    id,
    geometry: { type: 'Polygon', coordinates: [ring] },
    properties: { level_id: level, display_point: { type: 'Point', coordinates: [x + 0.5, 0.5] } },
  } as unknown as GeoJSONFeature
}

function link(origin: string, destination: string): GeoJSONFeature {
  return {
    type: 'Feature',
    id: `${origin}-${destination}`,
    geometry: null,
    properties: { origin: { id: origin }, destination: { id: destination } },
  } as unknown as GeoJSONFeature
}

describe('navigation graph', () => {
  // A - B - C in a row, D on its own.
  const units = [unit('A', 0), unit('B', 1), unit('C', 2), unit('D', 5)]
  const graph = buildNavGraph(units, [link('A', 'B'), link('B', 'C')])

  it('finds a route through the connecting room', () => {
    expect(findPath(graph, 'A', 'C')).toEqual(['A', 'B', 'C'])
  })

  it('returns the room itself when start and end are the same', () => {
    expect(findPath(graph, 'B', 'B')).toEqual(['B'])
  })

  it('returns null when no door connects the rooms', () => {
    expect(findPath(graph, 'A', 'D')).toBeNull()
  })

  it('returns null for unknown rooms', () => {
    expect(findPath(graph, 'A', 'nope')).toBeNull()
  })
})

describe('route to a desk', () => {
  const units = [unit('A', 0), unit('B', 1), unit('C', 2)]
  const graph = buildNavGraph(units, [link('A', 'B'), link('B', 'C')])
  const desk: Coord = [2.8, 0.2]

  it('ends at the desk instead of the centre of its room', () => {
    const coords = buildPathCoords(['A', 'B', 'C'], graph, [], 'L0', { end: desk })

    expect(coords[0]).toEqual([0.5, 0.5])
    expect(coords[coords.length - 1]).toEqual(desk)
  })

  it('leads from a desk to a desk in the same room', () => {
    const start: Coord = [2.2, 0.8]
    const coords = buildPathCoords(['C'], graph, [], 'L0', { start, end: desk })

    expect(coords[0]).toEqual(start)
    expect(coords[coords.length - 1]).toEqual(desk)
  })
})

describe('route legs', () => {
  const step = (id: string, levelImdfId: string | null) => ({ id, levelImdfId })

  it('groups the rooms of a route by storey, in walking order', () => {
    const legs = routeLegs([step('a', 'L0'), step('flur', 'L0'), step('treppe', 'L1'), step('b', 'L1')])
    expect(legs.map((l) => [l.levelImdfId, l.steps.map((s) => s.id)])).toEqual([
      ['L0', ['a', 'flur']],
      ['L1', ['treppe', 'b']],
    ])
  })

  it('keeps a storey the route comes back to as a leg of its own', () => {
    const legs = routeLegs([step('a', 'L0'), step('b', 'L1'), step('c', 'L0')])
    expect(legs.map((l) => l.levelImdfId)).toEqual(['L0', 'L1', 'L0'])
  })

  it('has no legs without a route', () => {
    expect(routeLegs([])).toEqual([])
  })
})
