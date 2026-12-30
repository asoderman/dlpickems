export type AdminStatus = {
  kind: 'ok' | 'error'
  text: string
}

/** An error status for a failed `send`. */
export function errorStatus(error: unknown): AdminStatus {
  return { kind: 'error', text: error instanceof Error ? error.message : String(error) }
}
