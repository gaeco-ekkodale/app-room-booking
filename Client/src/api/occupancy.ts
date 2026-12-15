// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { BuildingOccupancy } from '../types'
import { api } from './client'

export const getOccupancy = (buildingId: string, start: string, end: string) => {
  const query = new URLSearchParams({ start_time: start, end_time: end }).toString()
  return api.get<BuildingOccupancy>(`/buildings/${buildingId}/occupancy?${query}`)
}
