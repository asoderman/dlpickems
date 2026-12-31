import { expect, test } from 'vitest'
import { freeName, parseItemSetFile, toItemSetFile } from './itemSet'

const item = {
  id: 7,
  name: 'Headhunter',
  description: '',
  icon: null,
  price: 3200,
  effects: [{ stat: 'kills', multiplier: 1, add_points: 1.5 }],
}

test('an exported set can be read back, without ids', () => {
  const file = parseItemSetFile(JSON.stringify(toItemSetFile('Fun', [item])), 'x.json')
  const { id: _, ...rest } = item
  expect(file.name).toBe('Fun')
  expect(file.items).toEqual([rest])
})

test('a set without a name is called after its file', () => {
  const text = '{"format": "dl-fantasy-items", "version": 1, "items": []}'
  expect(parseItemSetFile(text, 'items-2026-12-30.json').name).toBe('items-2026-12-30')
})

test.each([
  ['{', 'not valid JSON'],
  ['null', 'not an exported item set'],
  ['[]', 'not an exported item set'],
  ['{"items": []}', 'not an exported item set'],
  ['{"format": "dl-fantasy-items", "version": 2, "items": []}', 'newer version'],
])('%s is refused', (text, message) => {
  expect(() => parseItemSetFile(text, 'x.json')).toThrow(message)
})

test('a name that is taken gets a number', () => {
  expect(freeName('Fun', ['Default'])).toBe('Fun')
  expect(freeName('Default', ['Default', 'Default (2)'])).toBe('Default (3)')
  expect(freeName('x'.repeat(70), ['x'.repeat(64)])).toBe(`${'x'.repeat(60)} (2)`)
})
