import { useState, useCallback } from 'react'
import Login from './Login.jsx'
import Register from './Register.jsx'
import Dashboard from './Dashboard.jsx'
import MFAChallenge from './MFAChallenge.jsx'
import { rememberDevice } from './utils/device.js'

function App() {
  const [page, setPage] = useState('login')
  const [token, setToken] = useState(null)
  const [riskInfo, setRiskInfo] = useState(null)
  const [challenge, setChallenge] = useState(null)

  function handleLogin(data) {
    setChallenge(null)
    if (data.mfa_verified && data.remember_device_token) {
      rememberDevice(data.remember_device_token)
    }
    setToken(data.access_token)

    setRiskInfo({
      riskLevel: data.risk_level,
      riskScore: data.risk_score,
      requiresMfa: data.requires_mfa,
      mfaVerified: data.mfa_verified,
      behavior: data.behavior,
    })

    localStorage.removeItem('token')
    localStorage.removeItem('user')

    setPage('dashboard')
  }

  const handleLogout = useCallback(() => {
    setToken(null)
    setRiskInfo(null)

    localStorage.removeItem('token')
    localStorage.removeItem('user')

    setPage('login')
  }, [])

  if (challenge) {
    return <MFAChallenge challenge={challenge} onVerified={handleLogin} onCancel={() => setChallenge(null)} />
  }

  if (page === 'dashboard' && token) {
    return (
      <Dashboard
        token={token}
        riskInfo={riskInfo}
        onLogout={handleLogout}
      />
    )
  }

  if (page === 'register') {
    return <Register onNavigate={setPage} />
  }

  return (
    <Login
      onNavigate={setPage}
      onLogin={handleLogin}
      onChallenge={setChallenge}
    />
  )
}

export default App
