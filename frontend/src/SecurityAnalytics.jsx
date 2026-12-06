import { useEffect, useState } from 'react'
import { componentText, fetchAnalytics } from './utils/analytics.js'

const outcomes = { success: 'Successful', failed: 'Failed', blocked: 'Blocked', mfa_required: 'MFA required' }
const levels = { low: 'Low', medium: 'Medium', high: 'High', unscored: 'Unscored' }
const icons = { total: '▦', success: '✓', failed: '×', blocked: '⊘', mfa_required: '◇' }
const components = [
  ['contextual_rules', 'Contextual rules'],
  ['statistical_behavior', 'Statistical typing score'],
  ['behavioral_ml', 'Behavioral ML'],
  ['contextual_ml', 'Contextual ML'],
]

function eventTime(event) {
  return new Date(event.created_at).toLocaleString()
}

function RiskCharts({ data, event, onSelect }) {
  const [range, setRange] = useState(20)
  const plotted = data.recent.slice(0, range).reverse()
  const total = Object.values(data.risk_distribution).reduce((sum, count) => sum + count, 0)
  let start = 0
  const slices = Object.keys(levels).map(key => {
    const end = start + (total ? data.risk_distribution[key] / total * 100 : 0)
    const slice = `var(--risk-${key}) ${start}% ${end}%`
    start = end
    return slice
  })
  return <div className="shield-chart-grid">
    <section className="shield-panel">
      <div className="shield-panel-head"><h2>Risk score trend</h2>
        <label className="shield-range">Recent events <select value={range} onChange={e => setRange(Number(e.target.value))}>
          <option value={20}>Last 20</option><option value={10}>Last 10</option><option value={5}>Last 5</option>
        </select></label>
      </div>
      {plotted.some(row => row.risk_score != null) ? <>
        <div className="shield-chart">
          <div className="shield-axis" aria-hidden="true"><span>100</span><span>75</span><span>50</span><span>25</span><span>0</span></div>
          <div className="shield-plot">
            {plotted.map(row => <button type="button" key={row.id} onClick={() => onSelect(row.id)}
              aria-pressed={event?.id === row.id} title={`${eventTime(row)} · ${row.risk_score ?? 'Unscored'}`}
              aria-label={`${eventTime(row)}, risk ${row.risk_score ?? 'unscored'}`}
              className={'shield-column risk-' + (row.risk_level ?? 'unscored')}>
              <span className={row.risk_score == null ? 'shield-unscored' : 'shield-bar'}
                style={{ '--height': (row.risk_score ?? 0) + '%' }} />
            </button>)}
          </div>
        </div>
        <div className="shield-chart-caption"><span>Oldest</span><span>Newest</span></div>
        <p className="shield-selection" aria-live="polite">{event && `${eventTime(event)} · ${event.risk_score == null ? 'Unscored' : event.risk_score + ' / 100'}`}</p>
      </> : <p className="shield-state">No scores in this range.</p>}
    </section>
    <section className="shield-panel">
      <div className="shield-panel-head"><h2>Risk distribution</h2><span>All events</span></div>
      <div className="shield-distribution">
        <div className="shield-donut" style={{ '--donut': total ? `conic-gradient(${slices.join(',')})` : 'var(--shield-line)' }}>
          <div><strong>{total}</strong><span>Events</span></div>
        </div>
        <ul>{Object.entries(levels).map(([key, label]) => (
          <li key={key} className={'risk-' + key}><i aria-hidden="true" />{label}<strong>{data.risk_distribution[key]}</strong></li>
        ))}</ul>
      </div>
    </section>
  </div>
}

function Contributions({ event }) {
  return <dl className="shield-contributions">
    {components.map(([key, label]) => (
      <div key={key}><dt>{label}</dt><dd>{componentText(event.components?.[key], key.endsWith('_ml'))}</dd></div>
    ))}
  </dl>
}

export default function SecurityAnalytics({ token, onLogout }) {
  const [data, setData] = useState(null)
  const [error, setError] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [selectedId, setSelectedId] = useState(null)
  const selected = data?.recent.find(row => row.id === selectedId) ??
    data?.recent.find(row => row.risk_score != null) ?? data?.recent[0]

  useEffect(() => {
    const controller = new AbortController()
    fetchAnalytics(token, controller.signal).then(result => {
      if (controller.signal.aborted) return
      if (result === null) onLogout()
      else setData(result)
    }).catch(() => {
      if (!controller.signal.aborted) setError(true)
    })
    return () => controller.abort()
  }, [token, onLogout, attempt])

  function refresh() {
    setData(null)
    setError(false)
    setAttempt(value => value + 1)
  }

  return (
    <section className="security-analytics" aria-labelledby="activity-heading">
      <div className="shield-panel-head"><h2 id="activity-heading">Authentication activity</h2>
        <button type="button" onClick={refresh} disabled={!data && !error}>{error ? 'Retry' : '↻ Refresh'}</button></div>
      {error && <p className="shield-state" role="alert">Unable to load authentication activity.</p>}
      {!data && !error && <p className="shield-state" role="status">Loading authentication activity…</p>}
      {data && <>
        <dl className="analytics-counts">
          {Object.entries({ total: 'Total events', ...outcomes }).map(([key, label]) => (
            <div key={key} data-outcome={key}><span className="shield-stat-icon" aria-hidden="true">{icons[key]}</span>
              <dt>{label}</dt><dd>{data.counts[key]}</dd></div>
          ))}
        </dl>
        <RiskCharts data={data} event={selected} onSelect={setSelectedId} />
        </>}
        <section id="risk-intelligence" className="shield-panel">
          <div className="shield-panel-head"><h2>Hybrid risk intelligence</h2>
            {selected && <span>{outcomes[selected.outcome]}</span>}</div>
          {selected ? <><p>Selected event · {eventTime(selected)}</p><Contributions event={selected} /></>
            : <p className="shield-state">{data ? 'No events available for risk inspection.' : 'Event details are unavailable.'}</p>}
        </section>
        <section id="authentication-history" className="shield-panel">
          <div className="shield-panel-head"><h2>Authentication history</h2><span>Latest 20 events</span></div>
          {!data?.recent.length && <p className="shield-state">{data ? 'No authentication events yet.' : 'History is unavailable.'}</p>}
          {data?.recent.map(event => (
            <details key={event.id}>
              <summary>
                <strong>{outcomes[event.outcome]}</strong>
                <time dateTime={event.created_at}>{eventTime(event)}</time>
                <span className={'risk-chip risk-' + (event.risk_level ?? 'unscored')}>
                  {levels[event.risk_level] ?? 'Unscored'}{event.risk_score != null && ` · ${event.risk_score}`}
                </span>
              </summary>
              {event.explanations.length ? (
                <ul>{event.explanations.map((text, index) => <li key={index}>{text}</li>)}</ul>
              ) : <p>No explanation was recorded for this event.</p>}
              <Contributions event={event} />
            </details>
          ))}
        </section>
    </section>
  )
}
