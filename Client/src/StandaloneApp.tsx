// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { ReactNode, useEffect } from 'react'
import { UserManager, WebStorageStateStore } from 'oidc-client-ts'
import { AuthProvider, useAuth } from 'react-oidc-context'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import BookingApp from './BookingApp'
import NavigationApp from './NavigationApp'
import MockHostNavigation from './mocks/MockHostNavigation'
import { bookingPath, navigationPath } from './shared/routing'

/**
 * StandaloneApp - local development only, never exposed via module federation.
 *
 * Plays the gaeco host: a mock menu with both entries and each module mounted under its route.
 * With VITE_KEYCLOAK_AUTHORITY set it signs in like the host does; without it the modules run
 * unauthenticated against a service in development mode.
 */
const authority = import.meta.env.VITE_KEYCLOAK_AUTHORITY

const userManager = authority
  ? new UserManager({
      authority,
      client_id: import.meta.env.VITE_KEYCLOAK_CLIENT_ID,
      scope: 'openid profile email',
      redirect_uri: `${window.location.origin}${bookingPath()}`,
      post_logout_redirect_uri: window.location.origin,
      userStore: new WebStorageStateStore({ store: window.sessionStorage }),
      monitorSession: true,
    })
  : null

function RequireSignIn({ children }: { children: ReactNode }) {
  const auth = useAuth()

  useEffect(() => {
    if (!auth.isAuthenticated && !auth.isLoading && !auth.activeNavigator && !auth.error) {
      void auth.signinRedirect()
    }
  }, [auth])

  if (!auth.isAuthenticated) {
    return <div className="p-8 text-sm text-gray-500">Anmeldung…</div>
  }
  return <>{children}</>
}

function Host() {
  return (
    <div className="flex h-screen flex-col overflow-hidden">
      <MockHostNavigation />
      <div className="flex-1 overflow-hidden">
        <Routes>
          <Route path={`${bookingPath()}/*`} element={<BookingApp />} />
          <Route path={`${navigationPath()}/*`} element={<NavigationApp />} />
          <Route path="*" element={<Navigate to={bookingPath()} replace />} />
        </Routes>
      </div>
    </div>
  )
}

export default function StandaloneApp() {
  if (!userManager) {
    return (
      <BrowserRouter>
        <Host />
      </BrowserRouter>
    )
  }
  return (
    <BrowserRouter>
      <AuthProvider
        userManager={userManager}
        onSigninCallback={() =>
          window.history.replaceState({}, document.title, window.location.pathname)
        }
      >
        <RequireSignIn>
          <Host />
        </RequireSignIn>
      </AuthProvider>
    </BrowserRouter>
  )
}
