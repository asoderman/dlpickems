import { expect, test } from 'vitest'
import {
  formatChange,
  formatDuration,
  formatEasternTime,
  formatDate,
  formatPercentile,
  formatPeriod,
  formatRank,
} from './format'
import { formatRecord } from './record'

test('Eastern time names the zone, which changes in summer', () => {
  expect(formatEasternTime('2027-01-06T21:00:00Z')).toMatch(/Jan 6, 2027.*4:00\sPM EST/)
  expect(formatEasternTime('2027-07-07T20:00:00Z')).toMatch(/Jul 7, 2027.*4:00\sPM EDT/)
})

test('a duration has two digits for the seconds', () => {
  expect(formatDuration(2050)).toBe('34:10')
  expect(formatDuration(61)).toBe('1:01')
})

test('a period can have unknown and open ends', () => {
  const [from, to] = ['2026-12-02T12:00:00Z', '2026-12-09T12:00:00Z']
  expect(formatPeriod(null, null)).toBe('')
  expect(formatPeriod(null, to)).toBe(`Until ${formatDate(to)}`)
  expect(formatPeriod(from, null)).toBe(`Since ${formatDate(from)}`)
  expect(formatPeriod('2099-01-01T12:00:00Z', null)).toMatch(/^From /)
  expect(formatPeriod(from, to)).toBe(`${formatDate(from)} – ${formatDate(to)}`)
  expect(formatPeriod(from, '2026-12-02T13:00:00Z')).toBe(formatDate(from))
})

test('ranks are ordinals', () => {
  expect([1, 2, 3, 4, 11, 12, 13, 21, 112].map(formatRank)).toEqual(
    ['1st', '2nd', '3rd', '4th', '11th', '12th', '13th', '21st', '112th'],
  )
})

test('only beating everyone is 100%', () => {
  expect(formatPercentile(99.8)).toBe('99%')
  expect(formatPercentile(100)).toBe('100%')
})

test('a change always has a sign', () => {
  expect([12.4, -3, 0].map((value) => formatChange(value, 1))).toEqual(
    ['+12.4', '−3.0', '+0.0'],
  )
})

test('a change that rounds to nothing is not a loss', () => {
  expect(formatChange(-1e-13, 2)).toBe('+0.00')
  expect(formatChange(-0.006, 2)).toBe('−0.01')
})

test('a record leaves out matches without a known result', () => {
  expect(formatRecord([true, false, null, true])).toBe('2 – 1')
})
