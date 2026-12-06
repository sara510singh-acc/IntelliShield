import { useEffect, useRef, useState } from 'react'
import { useKeystrokeCapture } from './utils/useKeystrokeCapture.js'

const enrollmentUrl = 'http://127.0.0.1:8000/auth/behavior/enrollment'

export default function BehavioralEnrollment({ token, onLogout }) {
  const { capture, bindings } = useKeystrokeCapture()
  const input = useRef(null)
  const [enrollment, setEnrollment] = useState(null)
  const [samples, setSamples] = useState([])
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    const controller = new AbortController()

    async function loadEnrollment() {
      try {
        const response = await fetch(enrollmentUrl, {
          headers: { Authorization: `Bearer ${token}` },
          signal: controller.signal,
        })
        if (response.status === 401) {
          onLogout()
          return
        }
        if (!response.ok) throw new Error()
        setEnrollment(await response.json())
      } catch (err) {
        if (err.name !== 'AbortError') setError('Unable to load typing enrollment.')
      }
    }

    loadEnrollment()
    return () => controller.abort()
  }, [token, onLogout])

  function addSample(event) {
    event.preventDefault()
    if (saving || samples.length >= 10) return
    const features = capture.features(input.current.value.length)
    input.current.value = ''
    capture.reset()
    input.current.focus()
    if (!features) {
      setError('Type the full password from an empty field and release every key before adding the sample.')
      return
    }
    setError('')
    setSamples((previous) => [...previous, features])
  }

  async function saveEnrollment() {
    if (saving || samples.length < 5) return
    input.current.value = ''
    capture.reset()
    setSaving(true)
    setError('')
    try {
      const response = await fetch(enrollmentUrl, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ samples }),
      })
      if (response.status === 401) {
        onLogout()
        return
      }
      if (response.status === 409) {
        setError('A provisional profile already exists. Sign in again to view its status.')
        return
      }
      if (!response.ok) throw new Error()
      setEnrollment(await response.json())
      setSamples([])
    } catch {
      setError('Unable to save typing enrollment.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <section aria-labelledby="enrollment-title">
      <h2 id="enrollment-title">Typing profile</h2>
      {error && <p role="alert">{error}</p>}
      {!enrollment && !error && <p role="status">Checking typing profile status…</p>}
      {enrollment?.status === 'provisional' && (
        <p>Provisional profile saved with {enrollment.sample_count} samples. Unusual typing can increase sign-in risk.</p>
      )}
      {enrollment?.status === 'not_enrolled' && (
        <>
          <p>Typing profile not enrolled.</p>
          <p>Type your sign-in password naturally 5 to 10 times. Only timing statistics are sent.</p>
          <form onSubmit={addSample}>
            <label htmlFor="typing-sample">Practice typing sample</label>
            <input
              {...bindings}
              id="typing-sample"
              ref={input}
              type="password"
              autoComplete="off"
              disabled={saving || samples.length >= 10}
            />
            <button type="submit" disabled={saving || samples.length >= 10}>Add sample</button>
          </form>
          <p role="status">{samples.length} of 5–10 valid samples collected.</p>
          <button type="button" onClick={saveEnrollment} disabled={saving || samples.length < 5}>
            {saving ? 'Saving…' : 'Save provisional profile'}
          </button>
        </>
      )}
    </section>
  )
}
