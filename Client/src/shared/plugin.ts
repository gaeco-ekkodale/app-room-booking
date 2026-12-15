// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import type { ComponentType } from 'react'

/** What is selected, shared by the apps and the viewers of the shell. */
export type Selection = { nodeId: string; classification?: string; useCaseId?: string }

export type FileRef = { url: string; format?: string; mimeType?: string; title?: string }

/**
 * The props the PluginHost passes to every plugin, app and viewer. Read them defensively: a host
 * without the viewer bar passes none of them.
 */
export type PluginProps = {
  showSnackbar?: (message: string, severity?: 'success' | 'info' | 'warning' | 'error') => void
  /** What is selected now. */
  selection?: Selection | null
  /** Changes the selection; showViewers opens the viewer bar. */
  select?: (selection: Selection | null, options?: { showViewers?: boolean }) => void
  /** Shows a file in the viewer for its format. */
  FileViewer?: ComponentType<{ file: FileRef }>
}

export type ViewerProps = PluginProps & { file?: FileRef }
