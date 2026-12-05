import assert from 'node:assert/strict'
import test from 'node:test'
import { challengeError, fetchMfaStatus, mfaApi, otpInput } from '../src/utils/mfa.js'

test('dashboard status lookup sends the session and accepts all enrollment states', async (t) => {
  const signal = new AbortController().signal
  const statuses = ['not_enrolled', 'pending', 'confirmed']
  t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, `${mfaApi}/status`)
    assert.equal(options.headers.Authorization, 'Bearer test-session')
    assert.equal(options.signal, signal)
    return Response.json({ status: statuses.shift() })
  })
  for (const expected of [...statuses]) {
    assert.equal(await fetchMfaStatus('test-session', signal), expected)
  }
})

test('unauthorized, unavailable, and unexpected status responses stay distinct', async (t) => {
  const responses = [
    new Response(null, { status: 401 }),
    new Response(null, { status: 503 }),
    Response.json({ status: 'unknown' }),
  ]
  t.mock.method(globalThis, 'fetch', async () => responses.shift())
  assert.equal(await fetchMfaStatus('test-session'), null)
  await assert.rejects(fetchMfaStatus('test-session'), /Unable to load/)
  await assert.rejects(fetchMfaStatus('test-session'), /Unexpected/)
})

test('OTP input keeps leading zeroes and strips separators', () => {
  assert.equal(otpInput('01 23-456'), '012345')
})

test('challenge errors distinguish retryable codes from terminal outcomes', () => {
  assert.equal(challengeError(401, 'mfa_otp_invalid').retry, true)
  assert.equal(challengeError(401, 'mfa_otp_replayed').retry, true)
  assert.equal(challengeError(429, 'mfa_otp_invalid').retry, false)
  assert.equal(challengeError(410, 'mfa_challenge_expired').retry, false)
  assert.equal(challengeError(409, 'mfa_challenge_used').retry, false)
})
