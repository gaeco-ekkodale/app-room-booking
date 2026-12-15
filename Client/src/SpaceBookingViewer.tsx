// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { SpaceBooking } from './components/SpaceBooking'
import { PluginShell } from './shared/PluginShell'
import type { ViewerProps } from './shared/plugin'
import './index.css'

/**
 * The viewer "Buchung" - exposed via module federation as ./SpaceBookingViewer, in a container of
 * its own (label app.mfe.viewer.*). The PluginHost shows it in its viewer bar while a room
 * (IfcSpace) or a piece of furniture (IfcFurniture) is selected, with a token of app-room-booking.
 */
export default function SpaceBookingViewer({ selection }: ViewerProps) {
  const nodeId = selection?.nodeId ?? null
  return (
    <PluginShell fill={false}>
      {nodeId ? (
        <SpaceBooking key={nodeId} nodeId={nodeId} />
      ) : (
        <p className="p-4 text-sm text-gray-500">Kein Raum und kein Arbeitsplatz ausgewählt.</p>
      )}
    </PluginShell>
  )
}
