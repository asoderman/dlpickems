/**
 * `fetch` for our backend. Its routes live under `/api`, apart from the page
 * URLs, so `/players/1` is the page and `/api/players/1` its data.
 */
export function apiFetch(path: string, init?: RequestInit): Promise<Response> {
  return fetch(`/api${path}`, init)
}
