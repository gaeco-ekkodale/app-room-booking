// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { AssignedUseCases } from '../types'
import { api } from './client'

/** The use cases assigned to the app in PlatformConfig; asking lets the service read new ones. */
export const getAssignedUseCases = () => api.get<AssignedUseCases>('/use-cases/assigned')
