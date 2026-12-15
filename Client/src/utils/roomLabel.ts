// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import type { GeoJSONFeature } from '../types'

/** A room as people know it: its number (IFC Name) and its name (IFC LongName), e.g. "1.01 · Besprechung". */
export function roomLabel(name?: string | null, longName?: string | null): string {
  if (name && longName && name !== longName) return `${name} · ${longName}`
  return name || longName || ''
}

/** The text of an IMDF label ({"und": "..."} or another language). */
function labelText(label: unknown): string | null {
  if (label && typeof label === 'object') return Object.values(label as Record<string, string>).find(Boolean) ?? null
  return typeof label === 'string' && label ? label : null
}

/** An IMDF unit's label: the number is its alt_name, the room name its name. */
export function unitLabel(f: GeoJSONFeature): string {
  return roomLabel(labelText(f.properties['alt_name']), labelText(f.properties['name']))
}

/** An IMDF feature's name, e.g. a piece of furniture. */
export function featureName(f: GeoJSONFeature): string {
  return labelText(f.properties['name']) ?? ''
}
