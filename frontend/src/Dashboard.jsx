import { useEffect, useState } from 'react'
import BehavioralEnrollment from './BehavioralEnrollment.jsx'
import MFASetup from './MFASetup.jsx'
import SecurityAnalytics from './SecurityAnalytics.jsx'
import './Dashboard.css'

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
    <div className="shield-dashboard">
      <aside className="shield-sidebar">
        <a className="shield-brand" href="#overview"><span aria-hidden="true">⬡</span> IntelliShield</a>
        <nav aria-label="Dashboard">
          <a href="#overview"><span aria-hidden="true">▦</span> Overview</a>
          <a href="#risk-intelligence"><span aria-hidden="true">⌁</span> Risk intelligence</a>
          <a href="#authentication-history"><span aria-hidden="true">◷</span> Authentication history</a>
          <a href="#account-protection"><span aria-hidden="true">◇</span> Account protection</a>
        </nav>
      </aside>
      <main className="shield-main" id="overview">
        <header className="shield-top">
          <span>Security console</span>
          <div>{user && <span className="shield-email">{user.email}</span>}
            <button onClick={onLogout}>Sign out</button></div>
        </header>
        {error ? <p className="shield-state" role="alert">{error}</p> : !user ? (
          <p className="shield-state" role="status">Verifying your session…</p>
        ) : (
          <div className="shield-content">
            <div className="shield-intro">
              <div><h1>Security overview</h1><p>Welcome back, {user.full_name}.</p></div>
              <dl className="shield-session">
                <div><dt>Session risk</dt><dd>{riskInfo?.riskScore ?? 'Unavailable'}</dd></div>
                <div><dt>Risk level</dt><dd><span className={'risk-chip risk-' + (riskInfo?.riskLevel ?? 'unscored')}>{riskInfo?.riskLevel ?? 'Unscored'}</span></dd></div>
                <div><dt>Session MFA</dt><dd>{riskInfo?.mfaVerified ? 'Verified' : riskInfo ? (riskInfo.requiresMfa ? 'Required' : 'Not required') : 'Unavailable'}</dd></div>
                <div><dt>Typing anomaly</dt><dd>{riskInfo?.behavior?.score ?? 'Unavailable'}</dd></div>
              </dl>
            </div>
            <SecurityAnalytics key={token} token={token} onLogout={onLogout} />
            <section id="account-protection" aria-labelledby="protection-heading">
              <h2 id="protection-heading">Account protection</h2>
              <div className="shield-protection">
                <BehavioralEnrollment token={token} onLogout={onLogout} />
                <MFASetup token={token} onLogout={onLogout} />
              </div>
            </section>
          </div>
        )}
      </main>
    </div>
  )
}

export default Dashboard
