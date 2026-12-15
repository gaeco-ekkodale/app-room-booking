// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { api } from './client'
import { Desk } from '../types'

export const getDesks = (roomId: string) =>
  api.get<Desk[]>(`/desks/?room_id=${roomId}`)

export const getDesk = (id: string) => api.get<Desk>(`/desks/${id}`)

/** Every desk and piece of furniture of a storey (the map matches them to its fixtures). */
export const getDesksOfLevel = (levelId: string) =>
  api.get<Desk[]>(`/desks/?level_id=${levelId}`)
