// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

// The building last chosen in either menu entry, so switching between them (or coming back)
// does not ask for it again. Per browser; storage can be unavailable (private mode), then
// nothing is remembered.
const KEY = 'roombooking.building'

export function readLastBuilding(): string | null {
  try {
    return window.localStorage.getItem(KEY)
  } catch {
    return null
  }
}

export function rememberBuilding(id: string): void {
  try {
    window.localStorage.setItem(KEY, id)
  } catch {
    // not remembered - the selector simply starts empty next time
  }
}
