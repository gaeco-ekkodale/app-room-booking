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
import { roomLabel, unitLabel } from './roomLabel'

describe('room label', () => {
  it('shows the number next to the name', () => {
    expect(roomLabel('1.01', 'Besprechung')).toBe('1.01 · Besprechung')
  })

  it('shows what there is', () => {
    expect(roomLabel('1.01', null)).toBe('1.01')
    expect(roomLabel(null, 'Besprechung')).toBe('Besprechung')
    expect(roomLabel('Flur', 'Flur')).toBe('Flur')
  })

  it('reads number and name of an IMDF unit', () => {
    const unit = (properties: Record<string, unknown>) => ({ type: 'Feature', properties }) as unknown as GeoJSONFeature
    expect(unitLabel(unit({ name: { und: 'Besprechung' }, alt_name: { und: '1.01' } }))).toBe('1.01 · Besprechung')
    expect(unitLabel(unit({ name: { und: '1.02' } }))).toBe('1.02')
  })
})
