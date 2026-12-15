// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { BuildingSettings, Choice } from '../types'
import { api } from './client'

export const getBuildingSettings = (buildingId: string) =>
  api.get<BuildingSettings>(`/admin/buildings/${buildingId}`)

export const updateBuildingSettings = (
  buildingId: string,
  data: { rooms_bookable_default?: boolean; desks_by_pattern?: boolean },
) => api.patch<BuildingSettings>(`/admin/buildings/${buildingId}`, data)

export const updateRoomSetting = (roomId: string, data: { bookable?: Choice; open_plan?: Choice }) =>
  api.patch<BuildingSettings>(`/admin/rooms/${roomId}`, data)

/** Releases ("yes"), locks ("no") or resets ("auto") every room of a storey. */
export const updateLevelSetting = (levelId: string, bookable: Choice) =>
  api.patch<BuildingSettings>(`/admin/levels/${levelId}`, { bookable })

export const updateFurnitureSetting = (deskId: string, bookable: Choice) =>
  api.patch<BuildingSettings>(`/admin/furniture/${deskId}`, { bookable })

/** One change for several rooms and furniture of a building ("auto" resets them). */
export const updateSelection = (
  buildingId: string,
  data: { rooms: string[]; furniture: string[]; bookable?: Choice; open_plan?: Choice },
) => api.patch<BuildingSettings>(`/admin/buildings/${buildingId}/selection`, data)
