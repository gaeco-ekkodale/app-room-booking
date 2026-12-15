// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { QueryKey, useQueryClient } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import ProgressSnackbar from './ProgressSnackbar'
import { GERMAN_PROGRESS_TEXTS, type ProgressActivity, type ProgressKind } from './progressBoard'
import { type StreamProgress, useProgressHub } from './useProgressHub'

type Source = {
  kind: ProgressKind
  busy: string
  done: string
  failed: string
  /** True when applied counts what is done; otherwise it is a read position. */
  counts?: boolean
  /** Queries showing what the stream brings, refetched once it is through. */
  refetch: QueryKey[]
}

/** The streams of the server's progress hub, in the order of the snackbar. */
const SOURCES: Record<string, Source> = {
  useCases: {
    kind: 'consume',
    busy: 'Use Cases werden gelesen',
    done: 'Use Cases gelesen',
    failed: 'Use Cases können nicht gelesen werden',
    refetch: [['buildings']],
  },
  graph: {
    kind: 'consume',
    busy: 'Gebäude werden aus dem Graphen gelesen',
    done: 'Gebäude aktualisiert',
    failed: 'Der Graph kann nicht gelesen werden',
    refetch: [['buildings'], ['building'], ['occupancy'], ['admin-settings'], ['levels'], ['rooms'], ['level-desks'], ['desks'], ['space-by-node']],
  },
  ifcFiles: {
    kind: 'consume',
    busy: 'IFC-Dateien werden gelesen',
    done: 'IFC-Dateien gelesen',
    failed: 'IFC-Dateien können nicht gelesen werden',
    refetch: [['buildings']],
  },
  floorPlans: {
    kind: 'process',
    busy: 'Grundrisse werden erzeugt',
    done: 'Grundrisse erzeugt',
    failed: 'IFC-Dateien können nicht geladen werden, neuer Versuch folgt',
    counts: true,
    refetch: [['buildings'], ['building'], ['levels'], ['rooms']],
  },
}

const ORDER = Object.keys(SOURCES)

const isBusy = (progress: StreamProgress) => progress.pending > 0 || progress.rereading || progress.retrying

const activityOf = (progress: StreamProgress, config: Source): ProgressActivity => {
  const counted = !config.counts
    ? { left: progress.pending, position: progress.applied }
    : progress.pending > 0
      ? { done: progress.applied, total: progress.applied + progress.pending }
      : {}
  if (progress.retrying) return { id: progress.source, kind: config.kind, title: config.failed, error: true, ...counted }
  return {
    id: progress.source,
    kind: config.kind,
    title: progress.rereading ? `${config.busy} (von vorn)` : config.busy,
    doneTitle: config.done,
    ...counted,
  }
}

/**
 * Shows in a snackbar what the RoomBooking server works on, from its own progress hub: the use
 * cases, state topics and IFC files it reads and the floor plans it converts. Once a stream is
 * through, the queries showing its data are refetched.
 */
export function RoomBookingProgress() {
  const queryClient = useQueryClient()
  const [activities, setActivities] = useState<ProgressActivity[]>([])
  const seen = useRef(new Map<string, StreamProgress>())

  useProgressHub(`${import.meta.env.VITE_API_URL}/hubs/progress`, (streams) => {
    const next: ProgressActivity[] = []
    for (const progress of [...streams].sort((a, b) => ORDER.indexOf(a.source) - ORDER.indexOf(b.source))) {
      const config = SOURCES[progress.source]
      if (!config) continue
      const previous = seen.current.get(progress.source)
      seen.current.set(progress.source, progress)
      if (isBusy(progress)) {
        next.push(activityOf(progress, config))
        continue
      }
      // Through: a small change between two messages shows only in a moved position.
      if (previous && (isBusy(previous) || previous.applied !== progress.applied))
        for (const queryKey of config.refetch) void queryClient.invalidateQueries({ queryKey })
    }
    setActivities(next)
  })

  return <ProgressSnackbar activities={activities} texts={GERMAN_PROGRESS_TEXTS} locale="de-DE" />
}
