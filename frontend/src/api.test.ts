import { afterEach, expect, test, vi } from 'vitest'
import { send } from './api'

function answer(body: BodyInit | null, status: number) {
  const fetch = vi.fn<typeof globalThis.fetch>(async () => new Response(body, { status }))
  vi.stubGlobal('fetch', fetch)
  return fetch
}

afterEach(() => vi.unstubAllGlobals())

test('sends JSON to the API and returns its answer', async () => {
  const fetch = answer('{"id": 1}', 201)
  expect(await send('POST', '/teams', { name: 'Cloud9' })).toEqual({ id: 1 })
  expect(fetch).toHaveBeenCalledWith(
    '/api/teams',
    expect.objectContaining({ method: 'POST', body: '{"name":"Cloud9"}' }),
  )
})

test('an answer without a body is fine', async () => {
  answer(null, 204)
  expect(await send('DELETE', '/teams/1')).toBeUndefined()
})

test.each([
  ['the message of an error', '{"detail": "Not enough souls"}', 'Not enough souls'],
  ['every problem with the input', '{"detail": [{"msg": "too long"}, {"msg": "too big"}]}', 'too long; too big'],
  ['the status when there is no message', '<html>', 'Request failed: 502'],
])('throws %s', async (_, body, message) => {
  answer(body, 502)
  await expect(send('POST', '/draft/reroll')).rejects.toThrow(message)
})
