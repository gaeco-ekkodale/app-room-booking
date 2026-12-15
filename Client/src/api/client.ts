// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

/** A failed request; `detail` is what the service said (a text, or an object such as the
 * conflict list of a batch booking). */
export class ApiError extends Error {
  constructor(
    public status: number,
    public detail: unknown,
  ) {
    const text =
      typeof detail === 'string'
        ? detail
        : Array.isArray(detail)
          ? // FastAPI validation errors (422): a list of { msg }.
            detail.map((d: { msg?: string }) => d.msg).filter(Boolean).join('; ') || `HTTP ${status}`
          : (detail as { message?: string } | undefined)?.message ?? `HTTP ${status}`
    super(text)
  }
}

// Base URL of the RoomBooking service, injected at container start (see env.d.ts).
const BASE = (import.meta.env.VITE_API_URL ?? '').replace(/\/+$/, '')

// The access token of the signed-in user. The host hands it over through react-oidc-context;
// PluginShell keeps this in sync, so the request helpers need no React context.
let accessToken: string | undefined

export function setAccessToken(token: string | undefined) {
  accessToken = token
}

async function request<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const headers: Record<string, string> = {
    ...(options.body && !(options.body instanceof FormData)
      ? { 'Content-Type': 'application/json' }
      : {}),
    ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
    ...(options.headers as Record<string, string> | undefined),
  }

  const res = await fetch(`${BASE}${path}`, { ...options, headers })

  if (res.status === 204) return undefined as T
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new ApiError(res.status, body.detail)
  }
  return res.json() as Promise<T>
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body: unknown) =>
    request<T>(path, { method: 'POST', body: JSON.stringify(body) }),
  postForm: <T>(path: string, form: FormData) =>
    request<T>(path, { method: 'POST', body: form }),
  patch: <T>(path: string, body: unknown) =>
    request<T>(path, { method: 'PATCH', body: JSON.stringify(body) }),
  delete: <T>(path: string) => request<T>(path, { method: 'DELETE' }),
}
