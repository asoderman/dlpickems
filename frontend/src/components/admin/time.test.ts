import { expect, test } from 'vitest'
import { fromInputTime, toInputTime } from './time'

test.each(['2027-01-06T21:00:00.000Z', '2027-07-07T20:30:00.000Z'])(
  '%s survives being edited in the local time zone',
  (iso) => {
    expect(toInputTime(iso)).toMatch(/^2027-\d\d-\d\dT\d\d:\d\d$/)
    expect(fromInputTime(toInputTime(iso))).toBe(iso)
  },
)
