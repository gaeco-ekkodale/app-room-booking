// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

import { useEffect, useRef } from 'react'

export interface ContextMenuItem {
  label: string
  danger?: boolean
  onSelect: () => void
}

/** A right-click menu at the pointer; closes on a click elsewhere, Escape or scrolling. */
export function ContextMenu({
  x,
  y,
  title,
  items,
  onClose,
}: {
  x: number
  y: number
  title?: string
  items: ContextMenuItem[]
  onClose: () => void
}) {
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const away = (e: Event) => {
      if (!ref.current?.contains(e.target as Node)) onClose()
    }
    const key = (e: KeyboardEvent) => e.key === 'Escape' && onClose()
    document.addEventListener('mousedown', away)
    document.addEventListener('keydown', key)
    document.addEventListener('wheel', onClose, { passive: true })
    return () => {
      document.removeEventListener('mousedown', away)
      document.removeEventListener('keydown', key)
      document.removeEventListener('wheel', onClose)
    }
  }, [onClose])

  return (
    <div
      ref={ref}
      role="menu"
      style={{ left: x, top: y }}
      className="fixed z-50 min-w-48 overflow-hidden rounded-lg border border-gray-200 bg-white py-1 text-sm shadow-lg"
      onContextMenu={(e) => e.preventDefault()}
    >
      {title && <div className="truncate px-3 py-1.5 text-xs font-medium text-gray-500">{title}</div>}
      {items.map((item) => (
        <button
          key={item.label}
          role="menuitem"
          onClick={() => {
            onClose()
            item.onSelect()
          }}
          className={`block w-full px-3 py-1.5 text-left hover:bg-gray-100 ${
            item.danger ? 'text-red-600' : 'text-gray-800'
          }`}
        >
          {item.label}
        </button>
      ))}
    </div>
  )
}
