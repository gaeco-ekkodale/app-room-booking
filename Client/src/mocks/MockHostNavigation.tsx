// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { NavLink } from 'react-router-dom'
import { bookingPath, navigationPath } from '../shared/routing'

/** Stands in for the gaeco host's side menu: one entry per exposed module. */
export default function MockHostNavigation() {
  const entry = ({ isActive }: { isActive: boolean }) =>
    `px-3 py-1.5 rounded-sm text-sm ${isActive ? 'bg-white/20 font-semibold' : 'hover:bg-white/10'}`

  return (
    <nav className="flex items-center gap-2 bg-slate-800 px-4 py-2 text-white">
      <span className="mr-4 text-sm font-semibold opacity-80">gaeco (mock host)</span>
      <NavLink to={bookingPath()} className={entry}>Raumbuchung</NavLink>
      <NavLink to={navigationPath()} className={entry}>Navigation</NavLink>
    </nav>
  )
}
