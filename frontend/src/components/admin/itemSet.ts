import type { Item } from '../../types'
import type { ItemSetFile } from './types'

const MAX_NAME = 64

/** A set as it is exported. Ids are left out: they differ between databases. */
export function toItemSetFile(name: string, items: Item[]): ItemSetFile {
  return {
    format: 'dl-fantasy-items',
    version: 1,
    name,
    items: items.map(({ name, description, icon, price, effects }) => ({
      name,
      description,
      icon,
      price,
      effects,
    })),
  }
}

/** Read an exported file. The backend checks the items themselves. */
export function parseItemSetFile(text: string, fileName: string): ItemSetFile {
  let value: Partial<ItemSetFile> | null
  try {
    value = JSON.parse(text) as Partial<ItemSetFile> | null
  } catch {
    throw new Error('This file is not valid JSON')
  }
  if (value?.format !== 'dl-fantasy-items' || !Array.isArray(value.items)) {
    throw new Error('This file is not an exported item set')
  }
  if (value.version !== 1) {
    throw new Error('This file is from a newer version of the site')
  }
  const name = typeof value.name === 'string' ? value.name.trim() : ''
  return { ...value, name: name || fileName.replace(/\.json$/i, '') } as ItemSetFile
}

/** The name, or with a number when it is taken: "Default (2)". */
export function freeName(name: string, taken: string[]): string {
  let result = name.slice(0, MAX_NAME)
  for (let number = 2; taken.includes(result); number++) {
    const suffix = ` (${number})`
    result = name.slice(0, MAX_NAME - suffix.length) + suffix
  }
  return result
}
