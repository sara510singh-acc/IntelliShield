import { useEffect, useState } from 'react'
import BehavioralEnrollment from './BehavioralEnrollment.jsx'
import MFASetup from './MFASetup.jsx'
import './App.css'

function Dashboard({ token, riskInfo, onLogout }) {
  const [user, setUser] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()

    async function fetchUser() {
      try {
        const response = await fetch(
          'http://127.0.0.1:8000/auth/me',
          {
            headers: {
              Authorization: `Bearer ${token}`,
            },
            signal: controller.signal,
          }
        )

        if (response.status === 401) {
          onLogout()
          return
        }

        if (!response.ok) {
          throw new Error('Unable to load profile')
        }

        const data = await response.json()
        setUser(data)
      } catch (err) {
        if (err.name !== 'AbortError') {
          setError('Unable to load your profile.')
        }
      }
    }

    fetchUser()

    return () => controller.abort()
  }, [token, onLogout])

  return (
    <main style={{ padding: '40px' }}>
      <header
        style={{
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
        }}
      >
        <h1>IntelliShield</h1>

        <button onClick={onLogout}>
          Logout
        </button>
      </header>

      {error ? (
        <p role="alert">{error}</p>
      ) : !user ? (
        <p>Verifying your session...</p>
      ) : (
        <>
          <h2>Welcome back, {user.full_name}</h2>

          <p>{user.email}</p>

          <hr />

          <h2>Security Overview</h2>

          <p>Session: Authenticated</p>

          <p>
            Risk Level: {riskInfo?.riskLevel ?? 'Unavailable'}
          </p>

          <p>
            Risk Score: {riskInfo?.riskScore ?? 'Unavailable'}
          </p>

          <p>
            MFA Required:{' '}
            {riskInfo
              ? riskInfo.requiresMfa ? 'Yes' : 'No'
              : 'Unavailable'}
          </p>
          {riskInfo?.mfaVerified && <p>Authenticator verified for this sign-in.</p>}

          <p>
            Typing anomaly score: {riskInfo?.behavior?.score ?? 'Unavailable'}
            {riskInfo?.behavior?.status === 'scored' && ' / 100 (provisional comparison)'}
          </p>
          <MFASetup token={token} onLogout={onLogout} />
          <BehavioralEnrollment token={token} onLogout={onLogout} />
        </>
      )}
    </main>
  )
}

export default Dashboard
