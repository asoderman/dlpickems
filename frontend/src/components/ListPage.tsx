import type { ReactNode } from 'react'
import { useFetch } from '../hooks/useFetch'

type ListPageProps<T> = {
  title: string
  /** API path returning the rows. */
  url: string
  /** A row's content, usually a link to its own page. */
  children: (row: T) => ReactNode
}

/** A plain list of everything of one kind. */
export function ListPage<T extends { id: number }>({
  title,
  url,
  children,
}: ListPageProps<T>) {
  const { data: rows, error } = useFetch<T[]>(url)

  return (
    <main>
      <h1>{title}</h1>
      {error !== null ? (
        <p className="error">{error}</p>
      ) : rows === null ? (
        <p>Loading…</p>
      ) : rows.length === 0 ? (
        <p>Nothing here yet.</p>
      ) : (
        <ul>
          {rows.map((row) => (
            <li key={row.id}>{children(row)}</li>
          ))}
        </ul>
      )}
    </main>
  )
}
