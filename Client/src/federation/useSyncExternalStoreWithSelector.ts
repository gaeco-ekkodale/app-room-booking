// Copyright (c) 2025 Ekkodale GmbH. All rights reserved.
//
// This file is part of the gaeco platform system.
//
// Use of this file is governed by the terms of the license
// in LICENSE.md at the root of this repository.
// Unauthorized copying, modification, distribution, or use of this file,
// via any medium, is strictly prohibited except as expressly permitted
// under that license.

// Stands in for `use-sync-external-store/shim/with-selector` (aliased in vite.config.ts), for the
// same reason as useSyncExternalStoreShim.ts. Ported from React's implementation of the package
// (MIT licence, Copyright (c) Meta Platforms, Inc. and affiliates), on top of React's own hook.
import { useDebugValue, useEffect, useMemo, useRef, useSyncExternalStore } from 'react'

type Instance<Selection> = { hasValue: boolean; value: Selection | null }
type Memo<Snapshot, Selection> = { has: boolean; snapshot?: Snapshot; selection?: Selection }

export function useSyncExternalStoreWithSelector<Snapshot, Selection>(
  subscribe: (onStoreChange: () => void) => () => void,
  getSnapshot: () => Snapshot,
  getServerSnapshot: undefined | null | (() => Snapshot),
  selector: (snapshot: Snapshot) => Selection,
  isEqual?: (a: Selection, b: Selection) => boolean,
): Selection {
  // The last committed selection; read only inside the selector, written after commit.
  const instRef = useRef<Instance<Selection>>({ hasValue: false, value: null })

  const [getSelection, getServerSelection] = useMemo(() => {
    const memo: Memo<Snapshot, Selection> = { has: false }

    const memoizedSelector = (nextSnapshot: Snapshot): Selection => {
      if (!memo.has) {
        memo.has = true
        memo.snapshot = nextSnapshot
        const nextSelection = selector(nextSnapshot)
        const inst = instRef.current
        if (isEqual !== undefined && inst.hasValue) {
          const current = inst.value as Selection
          if (isEqual(current, nextSelection)) return (memo.selection = current)
        }
        return (memo.selection = nextSelection)
      }
      const current = memo.selection as Selection
      if (Object.is(memo.snapshot, nextSnapshot)) return current
      const nextSelection = selector(nextSnapshot)
      if (isEqual !== undefined && isEqual(current, nextSelection)) {
        memo.snapshot = nextSnapshot
        return current
      }
      memo.snapshot = nextSnapshot
      return (memo.selection = nextSelection)
    }

    return [
      () => memoizedSelector(getSnapshot()),
      getServerSnapshot == null ? undefined : () => memoizedSelector(getServerSnapshot()),
    ]
  }, [getSnapshot, getServerSnapshot, selector, isEqual])

  const value = useSyncExternalStore(subscribe, getSelection, getServerSelection)
  useEffect(() => {
    instRef.current = { hasValue: true, value }
  }, [value])
  useDebugValue(value)
  return value
}
