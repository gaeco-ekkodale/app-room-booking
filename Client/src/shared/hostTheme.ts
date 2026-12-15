// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { createTheme } from '@mui/material'

/** A colour the PluginHost sets on the root; the host's own default when it runs on its own. */
const hostColour = (name: string, fallback: string) =>
  getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback

/**
 * The MUI theme (for the DataGrid) in the colours of the host. Made when the component mounts:
 * MUI derives shades from the colours, so it needs them as values.
 */
export const createHostTheme = () =>
  createTheme({
    palette: {
      primary: { main: hostColour('--app-color-primary', '#0d0599') },
      secondary: { main: hostColour('--app-color-secondary', '#98cdfa') },
    },
  })
