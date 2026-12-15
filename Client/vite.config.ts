// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import { federation } from '@module-federation/vite'
import { ENV_KEYS } from './env.d.ts'

// One remote, three exposed modules: two menu entries and the viewer "Buchung", each served by a
// container of its own (_docker/docker-compose.yml), all plugins of app-room-booking.
export default defineConfig(({ command }) => {
  const define: Record<string, string> = {}

  if (command === 'build') {
    // In every build, whatever its mode: placeholders that the Docker entrypoint replaces.
    ENV_KEYS.forEach((key) => {
      define[`import.meta.env.${key}`] = JSON.stringify(`${key}_PLACEHOLDER`)
    })
  }

  return {
    define,
    resolve: {
      // MUI X (DataGrid) uses the CommonJS package use-sync-external-store, which requires React
      // itself and so escapes the shared React below. These ES stand-ins use React's own hook.
      alias: [
        {
          find: /^use-sync-external-store\/shim\/with-selector(\.js)?$/,
          replacement: fileURLToPath(new URL('./src/federation/useSyncExternalStoreWithSelector.ts', import.meta.url)),
        },
        {
          find: /^use-sync-external-store\/shim(\/index)?(\.js)?$/,
          replacement: fileURLToPath(new URL('./src/federation/useSyncExternalStoreShim.ts', import.meta.url)),
        },
      ],
    },
    plugins: [
      react(),
      federation({
        name: 'room-booking',
        // Same path as before (dist/assets/remoteEntry.js), so the app.mfe.entrypointPath labels stay valid.
        filename: 'assets/remoteEntry.js',
        exposes: {
          './BookingApp': './src/BookingApp.tsx',
          './NavigationApp': './src/NavigationApp.tsx',
          // The viewer in the PluginHost's viewer bar (labels app.mfe.viewer.*).
          './SpaceBookingViewer': './src/SpaceBookingViewer.tsx',
        },
        // Must match the host (PluginHost): one React, one router, one OIDC context.
        shared: {
          react: { singleton: true },
          'react-dom': { singleton: true },
          'react-router-dom': { singleton: true },
          'react-oidc-context': { singleton: true },
        },
        dts: false,
      }),
    ],
    build: {
      target: 'esnext',
      minify: false,
      rolldownOptions: {
        input: {}, // No entries, so no classic bundle is generated
      },
    },
    server: {
      host: 'localhost',
      port: 3000,
      headers: {
        'Access-Control-Allow-Origin': '*',
      },
    },
  }
})
