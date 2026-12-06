import { useState } from 'react'
import { challengeError, mfaApi, otpInput } from './utils/mfa.js'

export default function MFAChallenge({ challenge, onVerified, onCancel }) {
  const [otp, setOtp] = useState('')
  const [remember, setRemember] = useState(false)
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)

  async function submit(event) {
    event.preventDefault()
    if (busy || otp.length !== 6 || error?.retry === false) return
    setBusy(true)
    setError(null)
    try {
      const response = await fetch(`${mfaApi}/verify`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          challenge_token: challenge.challenge_token,
          otp,
          remember_device: challenge.can_remember_device && remember,
        }),
      })
      const data = await response.json()
      if (response.ok) onVerified(data)
      else setError(challengeError(response.status, data.detail?.code))
    } catch {
      setError({ message: 'Unable to reach IntelliShield. Try again.', retry: true })
    } finally {
      setOtp('')
      setBusy(false)
    }
  }

  return (
    <main className="registration-page">
      <section className="registration-panel" aria-labelledby="mfa-title">
        <h1 id="mfa-title">Verify your sign-in</h1>
        <p>Enter the six-digit code from your authenticator app.</p>
        <form className="registration-form" onSubmit={submit}>
          <label htmlFor="verification-code">Authenticator code</label>
          <input id="verification-code" type="text" inputMode="numeric" autoComplete="one-time-code"
            value={otp} onChange={(event) => setOtp(otpInput(event.target.value))} disabled={busy} />
          {challenge.can_remember_device && (
            <label className="remember-device">
              <input type="checkbox" checked={remember} disabled={busy}
                onChange={(event) => setRemember(event.target.checked)} />
              Remember this device after verification
            </label>
          )}
          {error && <p className="form-error" role="alert">{error.message}</p>}
          <button className="submit-button" disabled={busy || otp.length !== 6 || error?.retry === false}>
            {busy ? 'Verifying…' : 'Verify and sign in'}
          </button>
          <button className="text-link-button" type="button" onClick={onCancel} disabled={busy}>Back to sign-in</button>
        </form>
      </section>
    </main>
  )
}
