import { useState, useCallback } from 'react'
import Login from './Login.jsx'
import Register from './Register.jsx'
import Dashboard from './Dashboard.jsx'

function App() {
  const [page, setPage] = useState('login')
  const [token, setToken] = useState(null)
  const [riskInfo, setRiskInfo] = useState(null)

  function handleLogin(data) {
    setToken(data.access_token)

    setRiskInfo({
      riskLevel: data.risk_level,
      riskScore: data.risk_score,
      requiresMfa: data.requires_mfa,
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
    />
  )
}

export default App
