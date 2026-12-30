/**
 * `fetch` for our backend. Its routes live under `/api`, apart from the page
 * URLs, so `/players/1` is the page and `/api/players/1` its data.
 */
export function apiFetch(path: string, init?: RequestInit): Promise<Response> {
  return fetch(`/api${path}`, init)
}

/** The message in an error response from the API. */
async function readError(response: Response): Promise<string> {
  const body = (await response.json().catch(() => null)) as
    | { detail?: string | { msg: string }[] }
    | null
  const detail = body?.detail
  if (Array.isArray(detail)) {
    return detail.map((issue) => issue.msg).join('; ')
  }
  return detail ?? `Request failed: ${response.status}`
}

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
