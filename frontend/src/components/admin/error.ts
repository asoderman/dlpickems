export type AdminStatus = {
  kind: 'ok' | 'error'
  text: string
}

/** Parse a FastAPI error body into a plain message. */
export async function readError(response: Response): Promise<string> {
  const body = (await response.json().catch(() => null)) as
    | { detail?: string | { msg: string }[] }
    | null
  const detail = body?.detail
  if (Array.isArray(detail)) {
    return detail.map((issue) => issue.msg).join('; ')
  }
  return detail ?? `Request failed: ${response.status}`
}
