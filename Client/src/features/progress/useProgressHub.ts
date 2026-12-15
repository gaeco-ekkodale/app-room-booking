// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { HttpTransportType, HubConnectionBuilder, LogLevel } from '@microsoft/signalr'
import { useEffect, useRef } from 'react'

/** Server method carrying the progress of every stream. */
const PROGRESS_CHANGED_EVENT = 'ProgressChanged'

/** One stream of the RoomBooking server: a topic it reads, or the floor plans it converts. */
export type StreamProgress = {
  /** `useCases`, `graph`, `ifcFiles` or `floorPlans`. */
  source: string
  /** What is left: messages not read yet, or IFC files waiting for their conversion. */
  pending: number
  /** The read position, or the floor plans that are ready. */
  applied: number
  subjectId: string | null
  /** True while the stream keeps failing and is tried again. */
  retrying: boolean
  /** True while a topic is read again from its start. */
  rereading: boolean
}

/**
 * Follows the progress hub of the RoomBooking server: `onProgress` receives every stream on
 * connecting and whenever one changed.
 *
 * The connection carries no token: the messages hold counts and ids only. Without the hub
 * everything still works, the user only sees no progress.
 */
export const useProgressHub = (hubUrl: string, onProgress: (progress: StreamProgress[]) => void) => {
  const onProgressRef = useRef(onProgress)

  useEffect(() => {
    onProgressRef.current = onProgress
  })

  useEffect(() => {
    let abandoned = false
    // Web sockets only and without credentials: the server answers any origin with a wildcard,
    // which a browser rejects with credentials.
    const connection = new HubConnectionBuilder()
      .withUrl(hubUrl, { withCredentials: false, transport: HttpTransportType.WebSockets })
      .configureLogging(LogLevel.Warning)
      .withAutomaticReconnect()
      .build()

    connection.on(PROGRESS_CHANGED_EVENT, (progress: StreamProgress[]) => onProgressRef.current(progress))

    connection.start().catch((error) => {
      // Stopping a connection that is still starting rejects the start.
      if (!abandoned) console.error('Progress unavailable:', error)
    })

    return () => {
      abandoned = true
      connection.stop().catch((error) => console.error('Failed to close the progress connection:', error))
    }
  }, [hubUrl])
}
