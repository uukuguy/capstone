import { useCallback, useEffect, useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from 'react'

export type UndoHistoryOptions<T> = {
  maxDepth?: number
  debounceMs?: number
  isEqual?: (a: T, b: T) => boolean
}

type HistoryState<T> = {
  past: T[]
  present: T
  future: T[]
}

function defaultEqual<T>(a: T, b: T): boolean {
  if (Object.is(a, b)) return true
  if (typeof a === 'object' && a !== null && typeof b === 'object' && b !== null) {
    try {
      return JSON.stringify(a) === JSON.stringify(b)
    } catch {
      return false
    }
  }
  return false
}

export function isUndoShortcut(event: Pick<KeyboardEvent, 'key' | 'metaKey' | 'ctrlKey' | 'shiftKey' | 'altKey'>): boolean {
  if (event.altKey) return false
  const mod = event.metaKey || event.ctrlKey
  return mod && !event.shiftKey && event.key.toLowerCase() === 'z'
}

export function isRedoShortcut(event: Pick<KeyboardEvent, 'key' | 'metaKey' | 'ctrlKey' | 'shiftKey' | 'altKey'>): boolean {
  if (event.altKey) return false
  const mod = event.metaKey || event.ctrlKey
  const key = event.key.toLowerCase()
  return (mod && event.shiftKey && key === 'z') || (event.ctrlKey && !event.metaKey && !event.shiftKey && key === 'y')
}

export function useUndoHistory<T>(initialValue: T | (() => T), options: UndoHistoryOptions<T> = {}) {
  const { maxDepth = 100, debounceMs = 400, isEqual = defaultEqual } = options
  const [state, setState] = useState<HistoryState<T>>(() => ({
    past: [],
    present: typeof initialValue === 'function' ? (initialValue as () => T)() : initialValue,
    future: [],
  }))

  // Track coalescing window for continuous typing so a burst of keystrokes
  // groups into one logical undo step without losing the pre-burst snapshot.
  const coalesceActiveRef = useRef(false)
  const coalesceTimerRef = useRef<number | undefined>(undefined)

  const clearCoalesce = useCallback(() => {
    coalesceActiveRef.current = false
    if (coalesceTimerRef.current !== undefined) {
      window.clearTimeout(coalesceTimerRef.current)
      coalesceTimerRef.current = undefined
    }
  }, [])

  useEffect(() => clearCoalesce, [clearCoalesce])

  const pushState = useCallback(
    (nextOrUpdater: T | ((current: T) => T), immediate: boolean) => {
      setState(prev => {
        const next = typeof nextOrUpdater === 'function'
          ? (nextOrUpdater as (current: T) => T)(prev.present)
          : nextOrUpdater
        if (isEqual(prev.present, next)) return prev

        if (!immediate && coalesceActiveRef.current) {
          // Update present in place while preserving the snapshot pushed at burst start.
          return {
            past: prev.past,
            present: next,
            future: [],
          }
        }

        const nextPast = [...prev.past, prev.present]
        const trimmedPast = nextPast.length > maxDepth ? nextPast.slice(nextPast.length - maxDepth) : nextPast
        return {
          past: trimmedPast,
          present: next,
          future: [],
        }
      })

      if (immediate) {
        clearCoalesce()
      } else {
        coalesceActiveRef.current = true
        if (coalesceTimerRef.current !== undefined) {
          window.clearTimeout(coalesceTimerRef.current)
        }
        coalesceTimerRef.current = window.setTimeout(() => {
          coalesceActiveRef.current = false
          coalesceTimerRef.current = undefined
        }, debounceMs)
      }
    },
    [clearCoalesce, debounceMs, isEqual, maxDepth],
  )

  const set = useCallback(
    (nextOrUpdater: T | ((current: T) => T)) => pushState(nextOrUpdater, false),
    [pushState],
  )

  const commit = useCallback(
    (nextOrUpdater: T | ((current: T) => T)) => pushState(nextOrUpdater, true),
    [pushState],
  )

  const undo = useCallback(() => {
    clearCoalesce()
    setState(prev => {
      if (prev.past.length === 0) return prev
      const previous = prev.past[prev.past.length - 1]
      return {
        past: prev.past.slice(0, -1),
        present: previous,
        future: [prev.present, ...prev.future].slice(0, maxDepth),
      }
    })
  }, [clearCoalesce, maxDepth])

  const redo = useCallback(() => {
    clearCoalesce()
    setState(prev => {
      if (prev.future.length === 0) return prev
      const [next, ...rest] = prev.future
      return {
        past: [...prev.past, prev.present].slice(-maxDepth),
        present: next,
        future: rest,
      }
    })
  }, [clearCoalesce, maxDepth])

  const reset = useCallback(
    (value: T) => {
      clearCoalesce()
      setState({ past: [], present: value, future: [] })
    },
    [clearCoalesce],
  )

  const handleKeyDown = useCallback(
    (event: ReactKeyboardEvent | KeyboardEvent) => {
      if (isUndoShortcut(event)) {
        event.preventDefault()
        undo()
        return true
      }
      if (isRedoShortcut(event)) {
        event.preventDefault()
        redo()
        return true
      }
      return false
    },
    [undo, redo],
  )

  return {
    value: state.present,
    canUndo: state.past.length > 0,
    canRedo: state.future.length > 0,
    undoCount: state.past.length,
    redoCount: state.future.length,
    set,
    commit,
    undo,
    redo,
    reset,
    handleKeyDown,
  }
}
