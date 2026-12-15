// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

// Stands in for `use-sync-external-store/shim` (aliased in vite.config.ts). The package is
// CommonJS and requires React itself; module federation only shares ES imports, so inside the
// PluginHost the shim ran on a second React and every hook in it failed. React 18 has the hook
// built in. Imported and exported again on purpose: federation rewrites `import` statements to the
// shared React, but not a re-export (`export { … } from 'react'`), which would bundle React again.
import { useSyncExternalStore as reactUseSyncExternalStore } from 'react'

export const useSyncExternalStore = reactUseSyncExternalStore
