import { apiFetch } from '../../api'
import { readError, type AdminStatus } from './error'

/** Send JSON, or a file as it is, and return the parsed body, or throw an Error with the API's message. */
export async function send<T>(
  method: 'POST' | 'PUT' | 'PATCH' | 'DELETE',
  url: string,
  body?: unknown,
): Promise<T> {
  const response = await apiFetch(url, {
    method,
    ...(body instanceof File
      ? { body }
      : {
          headers: { 'Content-Type': 'application/json' },
          body: body === undefined ? undefined : JSON.stringify(body),
        }),
  })
  if (!response.ok) {
    throw new Error(await readError(response))
  }
  return (response.status === 204 ? undefined : await response.json()) as T
}

/** An error status for a failed `send`. */
export function errorStatus(error: unknown): AdminStatus {
  return { kind: 'error', text: error instanceof Error ? error.message : String(error) }
}
