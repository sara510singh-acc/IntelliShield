export async function fetchAnalytics(token, signal, request = fetch) {
  const response = await request('http://127.0.0.1:8000/auth/analytics', {
    headers: { Authorization: `Bearer ${token}` },
    signal,
  })
  if (response.status === 401) return null
  if (!response.ok) throw new Error('Unable to load authentication activity')
  return response.json()
}

export function componentText(component, isModel) {
  const score = component?.score
  const points = component?.points
  if (score == null) return points == null ? 'Unavailable' : `Unavailable · ${points} points`
  const display = isModel ? `${score.toFixed(3)} classifier score` : `${score} / 100`
  return points == null ? display : `${display} · ${points} points`
}
