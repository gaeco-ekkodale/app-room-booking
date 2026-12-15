// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { api, ApiError } from './client'
import type { SpaceAtNode } from '../types'

/** The room or desk projected from a graph node, or null when RoomBooking does not know it. */
export async function getSpaceByNode(
  nodeId: string,
  range: { start: string; end: string } | null,
): Promise<SpaceAtNode | null> {
  const query = range ? `?${new URLSearchParams({ start_time: range.start, end_time: range.end })}` : ''
  try {
    return await api.get<SpaceAtNode>(`/spaces/by-node/${encodeURIComponent(nodeId)}${query}`)
  } catch (error) {
    if (error instanceof ApiError && error.status === 404) return null
    throw error
  }
}
