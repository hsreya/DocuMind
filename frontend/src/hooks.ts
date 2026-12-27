import { useCallback, useEffect, useRef, useState } from 'react'

import { ApiError } from './api'

export const errorMessage = (error: unknown) =>
  error instanceof ApiError ? error.message : 'Something went wrong. Please try again.'

/**
 * Loads data and keeps the last good result while it reloads. `load` must be memoised, and
 * a new `load` starts a new request. Answers that arrive out of order are dropped.
 */
export function useLoad<T>(load: () => Promise<T>) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<ApiError | Error | null>(null)
  const latest = useRef(0)

  const reload = useCallback(async () => {
    const id = ++latest.current
    try {
      const result = await load()
      if (id === latest.current) {
        setData(result)
        setError(null)
      }
    } catch (reason) {
      if (id === latest.current) setError(reason as Error)
    }
  }, [load])

  useEffect(() => {
    void reload()
    return () => {
      latest.current++
    }
  }, [reload])

  return { data, error, reload }
}

/** Calls `callback` repeatedly while `active` is true. */
export function usePolling(callback: () => Promise<void>, active: boolean, delay = 1000) {
  useEffect(() => {
    if (!active) return
    let timer: ReturnType<typeof setTimeout>
    let stopped = false
    const tick = async () => {
      await callback()
      if (!stopped) timer = setTimeout(tick, delay)
    }
    timer = setTimeout(tick, delay)
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  }, [callback, active, delay])
}
