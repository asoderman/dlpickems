export type AdminStatus = {
  kind: 'ok' | 'error'
  text: string
}

/** Parse a FastAPI error body into a plain message. */
export async function readError(response: Response): Promise<string> {
  const body = (await response.json().catch(() => null)) as
    | { detail?: string }
    | null
  return body?.detail ?? `Request failed: ${response.status}`
}
