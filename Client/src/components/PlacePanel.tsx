// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { Building, Level, Room } from '../types'
import { roomLabel } from '../utils/roomLabel'
import { levelLabel, placePath } from '../utils/labels'
import { Disclosure, Fields } from '../shared/components'

// The parts the room panel and the desk panel of the map share.

/** Room number and name, where it is in the building and what kind of room it is. */
export function PanelHeader({
  room,
  building,
  level,
  kind,
  onClose,
}: {
  room: Room
  building: Building
  level: Level | null
  kind: string
  onClose: () => void
}) {
  return (
    <div className="flex items-start justify-between mb-4">
      <div className="min-w-0">
        <p className="text-xs text-gray-500 mb-0.5">{placePath(building.name, level ? levelLabel(level) : null)}</p>
        <h2 className="font-semibold text-gray-900">{roomLabel(room.name, room.long_name)}</h2>
        <p className="text-xs text-gray-500 mt-0.5">{kind}</p>
      </div>
      <button
        type="button"
        onClick={onClose}
        aria-label="Schließen"
        className="text-gray-400 hover:text-gray-600 text-lg leading-none"
      >
        ✕
      </button>
    </div>
  )
}

/** Where the room comes from: the gaeco building graph, with the ids behind "Technische Details". */
export function Origin({ nodeId, globalId }: { nodeId?: string | null; globalId?: string | null }) {
  return (
    <div className="mt-4 space-y-1.5 border-t border-gray-100 pt-3">
      <p className="text-xs text-gray-500">
        {nodeId ? 'Raum aus dem gaeco-Gebäudegraph, Grundriss aus dem IFC-Modell.' : 'Grundriss aus dem IFC-Modell.'}
      </p>
      {(nodeId || globalId) && (
        <Disclosure summary="Technische Details">
          <Fields
            rows={[
              ['Knoten im Gebäudegraph', nodeId],
              ['IFC GlobalId', globalId],
            ]}
          />
        </Disclosure>
      )}
    </div>
  )
}
