import { useEffect, useState } from 'react'
import { fetchMfaStatus, mfaApi, otpInput } from './utils/mfa.js'

export default function MFASetup({ token, onLogout }) {
  const [status, setStatus] = useState(null)
  const [setup, setSetup] = useState(null)
  const [otp, setOtp] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [statusFailed, setStatusFailed] = useState(false)
  const [statusAttempt, setStatusAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    async function loadStatus() {
      try {
        const currentStatus = await fetchMfaStatus(token, controller.signal)
        if (controller.signal.aborted) return
        if (currentStatus === null) {
          onLogout()
          return
        }
        setStatus(currentStatus)
      } catch (err) {
        if (!controller.signal.aborted && err.name !== 'AbortError') setStatusFailed(true)
      }
    }
    loadStatus()
    return () => controller.abort()
  }, [token, onLogout, statusAttempt])

  function retryStatus() {
    setStatusFailed(false)
    setStatusAttempt((attempt) => attempt + 1)
  }

  async function submit(event, action) {
    event.preventDefault()
    if (busy) return
    const form = event.currentTarget
    const payload = action === 'enroll' ? { password: form.elements.password.value } : { otp }
    form.reset()
    setOtp('')
    setBusy(true)
    setError('')
    try {
      const response = await fetch(`${mfaApi}/${action}`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      })
      const data = await response.json()
      if (response.ok) {
        setSetup(action === 'enroll' ? data : null)
        setStatus(action === 'enroll' ? 'pending' : 'confirmed')
        return
      }
      const code = data.detail?.code
      if (response.status === 401 && !code) {
        onLogout()
        return
      }
      if (code === 'mfa_setup_not_pending') {
        setSetup(null)
        setStatus('not_enrolled')
      }
      if (code === 'mfa_already_confirmed') {
        setSetup(null)
        setStatus('confirmed')
        return
      }
      const messages = {
        mfa_credentials_invalid: 'The password is incorrect.',
        mfa_otp_invalid: 'That authenticator code is incorrect.',
        mfa_rate_limited: 'Too many attempts. Wait five minutes before trying again.',
        mfa_setup_not_pending: 'The setup expired. Enter your password to start again.',
      }
      setError(messages[code] || 'Unable to complete authenticator setup.')
    } catch {
      setError('Unable to reach IntelliShield.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section aria-labelledby="mfa-setup-title">
      <h2 id="mfa-setup-title">Authenticator app setup</h2>
      {status === null && !statusFailed && <p role="status">Checking authenticator status…</p>}
      {statusFailed && (
        <>
          <p role="alert">Unable to load authenticator status. Try again to continue setup.</p>
          <button type="button" onClick={retryStatus}>Retry authenticator status</button>
        </>
      )}
      {error && <p role="alert">{error}</p>}
      {status === 'confirmed' && <p>Authenticator confirmed.</p>}
      {status === 'not_enrolled' && <p>Authenticator not enrolled.</p>}
      {status === 'pending' && <p>Authenticator confirmation pending.</p>}
      {(status === 'not_enrolled' || status === 'pending') && !setup && (
        <form onSubmit={(event) => submit(event, 'enroll')}>
          <label htmlFor="mfa-password">Confirm your password</label>
          <input id="mfa-password" name="password" type="password" autoComplete="current-password" required disabled={busy} />
          <button disabled={busy}>{status === 'pending' ? 'Show setup key again' : 'Set up authenticator'}</button>
        </form>
      )}
      {setup && (
        <>
          <p>Scan this QR code in your authenticator app or enter the setup key manually.</p>
          <img src={setup.qr_code} alt="Authenticator setup QR code" width="200" height="200" style={{ background: 'white' }} />
          <p>Setup key <code>{setup.setup_key}</code></p>
        </>
      )}
      {status === 'pending' && (
        <form onSubmit={(event) => submit(event, 'confirm')}>
          <label htmlFor="setup-otp">Authenticator code</label>
          <input id="setup-otp" type="text" autoComplete="one-time-code" inputMode="numeric"
            value={otp} onChange={(event) => setOtp(otpInput(event.target.value))} disabled={busy} />
          <button disabled={busy || otp.length !== 6}>Confirm authenticator</button>
        </form>
      )}
    </section>
  )
}
