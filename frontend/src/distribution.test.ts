import { expect, test } from 'vitest'
import { axisTicks, distribute, shareBelow } from './distribution'

const SCORES = [400, 480, 500, 510, 520, 600]

test('the curve is highest where most scores are', () => {
  const result = distribute(SCORES, 450)
  const top = result?.curve.find((point) => point.height > 0.999)
  expect(top?.score).toBeGreaterThan(480)
  expect(top?.score).toBeLessThan(520)
  expect(result?.heightAt(505)).toBeGreaterThan(result?.heightAt(400) ?? 1)
})

test('the axis has room for a score far from the others', () => {
  expect(distribute(SCORES, 2000)?.max).toBeGreaterThan(2000)
  expect(distribute(SCORES, 10)?.min).toBe(0)
  expect(distribute(SCORES, -50)?.min).toBeLessThan(-50)
})

test('there is no curve for a few scores, or only equal ones', () => {
  expect(distribute([1, 2, 3, 4], 2)).toBeNull()
  expect(distribute([5, 5, 5, 5, 5, 5], 5)).toBeNull()
  // Their average is not exactly the same.
  expect(distribute(Array(5).fill(212.47), 212.47)).toBeNull()
  expect(distribute(Array(5).fill(212.47), 400)).toBeNull()
  // Half of them equal is fine.
  expect(distribute([5, 5, 5, 5, 5, 9], 5)).not.toBeNull()
})

test('close scores make the peak, however far away another one is', () => {
  for (const [others, own] of [
    [[500, 500.01, 500.01, 500.02, 900], 700],
    [[500, 501, 502, 503, 504], 3000],
    [[500, 501, 502, 503, 504], 1_000_000],
  ] as [number[], number][]) {
    const result = distribute(others, own)
    const height = result?.heightAt(others[2]) ?? 0
    expect(height).toBeGreaterThan(0.9)
    expect(height).toBeLessThan(1.05)
    expect(result?.curve.every((point) => point.height <= 1)).toBe(true)
  }
})

test('shares count ties as half', () => {
  expect(shareBelow([1, 2, 3], 5)).toBe(100)
  expect(shareBelow([1, 2, 3], 2)).toBe(50)
})

test('axis ticks are round numbers within the axis', () => {
  expect(axisTicks(130, 1210)).toEqual([500, 1000])
  expect(axisTicks(0, 800)).toEqual([0, 200, 400, 600, 800])
})
