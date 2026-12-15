// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { useQuery } from '@tanstack/react-query'
import { getAssignedUseCases } from '../api/useCases'

/** Whether the app reads the graph but has no use case assigned in PlatformConfig. */
export function useNoUseCase() {
  const { data } = useQuery({ queryKey: ['assigned-use-cases'], queryFn: getAssignedUseCases })
  return !!data?.graph && data.use_cases.length === 0
}
