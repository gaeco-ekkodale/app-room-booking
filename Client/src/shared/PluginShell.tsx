// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { ReactNode, useContext, useState } from 'react'
import { AuthContext } from 'react-oidc-context'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { setAccessToken } from '../api/client'
import ProgressSnackbar from '../features/progress/ProgressSnackbar'
import { GERMAN_PROGRESS_TEXTS } from '../features/progress/progressBoard'
import { RoomBookingProgress } from '../features/progress/RoomBookingProgress'

/**
 * What the exposed modules (BookingApp, NavigationApp, SpaceBookingViewer) need around them: a
 * query cache, the user's access token for the API and the snackbar for the notices (`notify`); a
 * menu entry also shows the server's progress in it.
 *
 * The host (PluginHost) renders each plugin inside its own react-oidc-context AuthProvider, with a
 * token exchanged for that plugin's Keycloak client. The context is read directly instead of via
 * useAuth(), which throws without a provider - StandaloneApp runs without one when no Keycloak is
 * configured (service in development mode).
 */
export function PluginShell({ children, fill = true }: { children: ReactNode; fill?: boolean }) {
  // Created once: the OIDC context changes on sign-in and on every silent renew, and a client
  // built in the render body would throw the cache away each time (see Map Viewer's App.tsx).
  const [queryClient] = useState(
    () => new QueryClient({ defaultOptions: { queries: { staleTime: 30_000, retry: 1 } } }),
  )
  const auth = useContext(AuthContext)

  // Set during render, not in an effect: the first queries of the children start in the same
  // commit and must already carry the token.
  setAccessToken(auth?.user?.access_token)

  return (
    <QueryClientProvider client={queryClient}>
      <ProgressSnackbar texts={GERMAN_PROGRESS_TEXTS} locale="de-DE" />
      {/* A menu entry fills the plugin area; a viewer sits plain in the host's viewer bar. */}
      {fill ? (
        <div className="flex h-full w-full flex-col overflow-hidden bg-light">
          <RoomBookingProgress />
          {children}
        </div>
      ) : (
        <div className="w-full">{children}</div>
      )}
    </QueryClientProvider>
  )
}
