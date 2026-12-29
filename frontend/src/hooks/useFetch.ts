import { useCallback, useEffect, useRef, useState } from 'react'
import { apiFetch } from '../api'

type FetchResult<T> = { url: string; data: T | null; error: string | null }

/**
 * Minimal fetch hook: GET `url` and expose `data` / `error`, both null while
 * loading. Pass `null` to skip the request (e.g. when the URL is only known
 * after another fetch resolves). Cancels stale requests when the URL changes or
 * the component unmounts.
 */
export function useFetch<T>(url: string | null) {
  const [result, setResult] = useState<FetchResult<T> | null>(null)

  useEffect(() => {
    if (url === null) {
      return
    }
    let cancelled = false

    apiFetch(url)
      .then((response) => {
        if (!response.ok) {
          throw new Error(`Request failed: ${response.status}`)
        }
        return response.json() as Promise<T>
      })
      .then((data) => {
        if (!cancelled) {
          setResult({ url, data, error: null })
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          const error = err instanceof Error ? err.message : String(err)
          setResult({ url, data: null, error })
        }
      })

    return () => {
      cancelled = true
    }
  }, [url])

  // The previous URL's result stays in state until the new one arrives.
  const current = result?.url === url ? result : null
  return {
    data: current?.data ?? null,
    error: current?.error ?? null,
    /** Settled, for endpoints that can answer null. */
    loaded: current !== null,
  }
}

/**
 * Like `useFetch`, but for lists that are edited in place (admin tabs): expose
 * a `reload` callback to re-fetch after a write. Errors are reported via
 * `error`, which also clears once the load succeeds again.
 */
export function useListFetch<T>(url: string) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState<string | null>(null)

  // Reloads can overlap and finish out of order; only the newest one counts.
  const newest = useRef(0)

  const load = useCallback(async () => {
    const id = ++newest.current
    try {
      const response = await apiFetch(url)
      if (!response.ok) {
        throw new Error(`Request failed: ${response.status}`)
      }
      const result = (await response.json()) as T
      if (id === newest.current) {
        setData(result)
        setError(null)
      }
    } catch (err: unknown) {
      if (id === newest.current) {
        setError(err instanceof Error ? err.message : String(err))
      }
    }
  }, [url])

  useEffect(() => {
    // oxlint-disable-next-line react/set-state-in-effect -- fetch-on-mount; state is set after await.
    void load()
  }, [load])

  return { data, error, reload: load }
}