import { expect, test } from 'vitest'
import { formatDuration, formatEasternTime } from './format'
import { formatRecord } from './record'

test('Eastern time names the zone, which changes in summer', () => {
  expect(formatEasternTime('2027-01-06T21:00:00Z')).toMatch(/Jan 6, 2027.*4:00\sPM EST/)
  expect(formatEasternTime('2027-07-07T20:00:00Z')).toMatch(/Jul 7, 2027.*4:00\sPM EDT/)
})

test('a duration has two digits for the seconds', () => {
  expect(formatDuration(2050)).toBe('34:10')
  expect(formatDuration(61)).toBe('1:01')
})

test('a record leaves out matches without a known result', () => {
  expect(formatRecord([true, false, null, true])).toBe('2 – 1')
})
