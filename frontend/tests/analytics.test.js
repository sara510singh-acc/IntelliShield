import test from 'node:test'
import assert from 'node:assert/strict'
import { componentText, fetchAnalytics } from '../src/utils/analytics.js'

test('activity request is scoped by the bearer session and supports cancellation', async () => {
  const { signal } = new AbortController()
  const empty = { counts: { total: 0 }, recent: [] }
  const data = await fetchAnalytics('test-token', signal, async (url, options) => {
    assert.equal(new URL(url).pathname, '/auth/analytics')
    assert.equal(new URL(url).search, '')
    assert.equal(options.headers.Authorization, 'Bearer test-token')
    assert.equal(options.signal, signal)
    return { ok: true, json: async () => empty }
  })
  assert.deepEqual(data, empty)
})

test('activity distinguishes expired sessions from retryable request failures', async () => {
  assert.equal(await fetchAnalytics('test', undefined, async () => ({ status: 401 })), null)
  await assert.rejects(fetchAnalytics('test', undefined, async () => ({ status: 503 })), /Unable to load/)
})

test('risk display preserves zero, missing legacy values, and classifier score units', () => {
  assert.equal(componentText(undefined, false), 'Unavailable')
  assert.equal(componentText({ score: 0, points: null }, false), '0 / 100')
  assert.equal(componentText({ score: null, points: 0 }, true), 'Unavailable · 0 points')
  assert.equal(componentText({ score: 0.6012, points: 15 }, true), '0.601 classifier score · 15 points')
})
