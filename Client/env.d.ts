// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

// ============================================================================
// Environment Schema
// ============================================================================
// Runtime values of the Docker image: every key below gets a placeholder at build time
// (vite.config.ts) that _docker/docker-entrypoint.sh replaces when the container starts.
// null = required, a string = default. Both menu entries run the same image, so both get the
// mount routes of both entries - that is how the booking list links into the navigation.
export const ENV_SCHEMA = {
  VITE_API_URL: null,
  VITE_BOOKING_PATH: "/room-booking",
  VITE_NAVIGATION_PATH: "/room-navigation",
} as const;

// Variables only used in StandaloneApp (local development / standalone mode).
// StandaloneApp is NOT exported via module federation and therefore these
// variables do NOT need to be provided in Docker. Set them in .env.
export const DEV_ONLY_ENV_SCHEMA = {
  VITE_KEYCLOAK_AUTHORITY: null,
  VITE_KEYCLOAK_CLIENT_ID: null,
} as const;

// ============================================================================
// Auto-generated TypeScript Types (Do not modify below this line)
// ============================================================================

// Only ENV_SCHEMA keys get Docker placeholder injection (see vite.config.ts). The Docker
// entrypoint reads the ENV_SCHEMA block itself: null = required, a string = default.
export const ENV_KEYS = Object.keys(ENV_SCHEMA) as Array<keyof typeof ENV_SCHEMA>;

type GeneratedEnv = {
  readonly [K in keyof typeof ENV_SCHEMA]: string;
} & {
  readonly [K in keyof typeof DEV_ONLY_ENV_SCHEMA]: string;
};

declare global {
  // eslint-disable-next-line @typescript-eslint/no-empty-object-type -- augments Vite's ImportMetaEnv
  interface ImportMetaEnv extends GeneratedEnv {}
  interface ImportMeta {
    readonly env: ImportMetaEnv;
  }
}

export {};
