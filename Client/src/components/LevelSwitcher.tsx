// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { Level } from '../types'
import { levelLabel } from '../utils/labels'

interface Props {
  levels: Level[]
  selected: Level | null
  onChange: (level: Level) => void
}

/** The storeys of the floor plan, stacked like the building: the top storey first. */
export function LevelSwitcher({ levels, selected, onChange }: Props) {
  const sorted = [...levels].sort((a, b) => b.ordinal - a.ordinal)

  return (
    <div className="flex flex-col gap-1" role="group" aria-label="Geschoss">
      <p className="text-xs font-semibold text-gray-500 uppercase tracking-wide px-1 mb-1">
        Geschoss
      </p>
      {sorted.map((level) => (
        <button
          key={level.id}
          onClick={() => onChange(level)}
          aria-pressed={selected?.id === level.id}
          className={`text-left px-3 py-2 rounded-lg text-sm transition-colors ${
            selected?.id === level.id
              ? 'bg-primary text-white font-medium'
              : 'text-gray-700 hover:bg-gray-100'
          }`}
        >
          {levelLabel(level)}
        </button>
      ))}
    </div>
  )
}
