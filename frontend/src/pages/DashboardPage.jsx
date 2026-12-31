import { useState, useEffect, useCallback } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import ErrorState from '../components/ErrorState'

const RISK_LEVELS = ['', 'critical', 'high', 'medium', 'low']
const MODES = ['', 'sea', 'air', 'road', 'rail', 'multimodal']

function RiskBadge({ level }) {
  return <span className={`badge badge-${level}`}>{level}</span>
}

function StatCard({ label, value, sub, color }) {
  return (
    <div className="card" style={{ flex: '1 1 130px' }}>
      <div style={{ color: 'var(--text-secondary)', fontSize: '0.75rem', textTransform: 'uppercase', letterSpacing: '0.05em' }}>{label}</div>
      <div style={{ fontSize: '2rem', fontWeight: 700, color: color || 'var(--text-primary)', margin: '0.25rem 0' }}>{value}</div>
      {sub && <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>{sub}</div>}
    </div>
  )
}

export default function DashboardPage() {
  const [data, setData] = useState(null)
  const [summary, setSummary] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  const [filters, setFilters] = useState({ search: '', risk_level: '', carrier: '', mode: '', page: 1 })
  const navigate = useNavigate()

  const fetchData = useCallback(async () => {
    setLoading(true)
    setError(false)
    try {
      const params = { page: filters.page, page_size: 20 }
      if (filters.search) params.search = filters.search
      if (filters.risk_level) params.risk_level = filters.risk_level
      if (filters.carrier) params.carrier = filters.carrier
      if (filters.mode) params.mode = filters.mode
      const { data: result } = await api.getAtRisk(params)
      setData(result)
    } catch {
      setError(true)
    } finally {
      setLoading(false)
    }
  }, [filters])

  useEffect(() => { fetchData() }, [fetchData])

  useEffect(() => {
    api.getSummary().then(({ data: s }) => setSummary(s)).catch(() => {})
  }, [])

  const counts = summary || {}

  return (
    <div>
      <div style={{ marginBottom: '1.5rem' }}>
        <h1 style={{ fontSize: '1.5rem', fontWeight: 700 }}>Control Tower Dashboard</h1>
        <p style={{ color: 'var(--text-secondary)', marginTop: 4 }}>
          In-transit shipments ranked by delay risk
        </p>
      </div>

      {/* Stat cards */}
      <div style={{ display: 'flex', gap: '1rem', marginBottom: '1.5rem', flexWrap: 'wrap' }}>
        <StatCard label="In transit" value={summary?.total ?? '—'} />
        <StatCard label="Critical" value={counts.critical ?? '—'} color="var(--danger)" />
        <StatCard label="High" value={counts.high ?? '—'} color="var(--high)" />
        <StatCard label="Medium" value={counts.medium ?? '—'} color="var(--medium)" />
        <StatCard label="Low" value={counts.low ?? '—'} color="var(--low)" />
      </div>

      {/* Filters */}
      <div className="card" style={{ marginBottom: '1rem', display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'flex-end' }}>
        <div style={{ flex: 2, minWidth: 180 }}>
          <label style={{ display: 'block', marginBottom: 4, fontSize: '0.75rem', color: 'var(--text-secondary)' }}>Shipment ID</label>
          <input placeholder="Search by shipment ID…" value={filters.search}
            onChange={e => setFilters(f => ({ ...f, search: e.target.value, page: 1 }))} />
        </div>
        <div style={{ flex: 1, minWidth: 140 }}>
          <label style={{ display: 'block', marginBottom: 4, fontSize: '0.75rem', color: 'var(--text-secondary)' }}>Risk Level</label>
          <select value={filters.risk_level} onChange={e => setFilters(f => ({ ...f, risk_level: e.target.value, page: 1 }))}>
            {RISK_LEVELS.map(r => <option key={r} value={r}>{r || 'All levels'}</option>)}
          </select>
        </div>
        <div style={{ flex: 1, minWidth: 140 }}>
          <label style={{ display: 'block', marginBottom: 4, fontSize: '0.75rem', color: 'var(--text-secondary)' }}>Mode</label>
          <select value={filters.mode} onChange={e => setFilters(f => ({ ...f, mode: e.target.value, page: 1 }))}>
            {MODES.map(m => <option key={m} value={m}>{m || 'All modes'}</option>)}
          </select>
        </div>
        <div style={{ flex: 2, minWidth: 180 }}>
          <label style={{ display: 'block', marginBottom: 4, fontSize: '0.75rem', color: 'var(--text-secondary)' }}>Carrier</label>
          <input placeholder="Filter by carrier…" value={filters.carrier}
            onChange={e => setFilters(f => ({ ...f, carrier: e.target.value, page: 1 }))} />
        </div>
        <button className="btn-secondary" onClick={() => setFilters({ search: '', risk_level: '', carrier: '', mode: '', page: 1 })}>
          Clear
        </button>
      </div>

      {/* Table */}
      <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
        {loading ? (
          <div className="spinner" />
        ) : error ? (
          <ErrorState message="Could not load shipments. Check that the backend is running." onRetry={fetchData} />
        ) : (
          <>
            <div className="table-scroll"><table>
              <thead>
                <tr>
                  <th>Shipment ID</th>
                  <th>Risk</th>
                  <th>Score</th>
                  <th>Carrier</th>
                  <th>Mode</th>
                  <th>Lane</th>
                  <th>Planned Arrival</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {data?.items?.length === 0 && (
                  <tr><td colSpan={8} style={{ textAlign: 'center', color: 'var(--text-secondary)', padding: '2rem' }}>No shipments found</td></tr>
                )}
                {data?.items?.map(s => (
                  <tr key={s.id} style={{ cursor: 'pointer' }}
                    onClick={() => navigate(`/shipments/${s.shipment_id}`)}>
                    <td style={{ color: 'var(--accent)', fontWeight: 500 }}>{s.shipment_id}</td>
                    <td><RiskBadge level={s.risk_score?.risk_level || 'low'} /></td>
                    <td style={{ fontWeight: 600 }}>{s.risk_score?.score?.toFixed(1) ?? '—'}</td>
                    <td>{s.carrier}</td>
                    <td style={{ textTransform: 'capitalize' }}>{s.mode}</td>
                    <td style={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
                      {s.lane?.origin_port} → {s.lane?.destination_port}
                    </td>
                    <td style={{ fontSize: '0.8rem' }}>
                      {new Date(s.planned_arrival).toLocaleDateString()}
                    </td>
                    <td style={{ textTransform: 'capitalize', fontSize: '0.8rem' }}>{s.status}</td>
                  </tr>
                ))}
              </tbody>
            </table></div>

            {/* Pagination */}
            {data && data.pages > 1 && (
              <div style={{ padding: '1rem', display: 'flex', gap: 8, justifyContent: 'center' }}>
                <button className="btn-secondary" disabled={filters.page === 1}
                  onClick={() => setFilters(f => ({ ...f, page: f.page - 1 }))}>← Prev</button>
                <span style={{ lineHeight: '32px', fontSize: '0.875rem', color: 'var(--text-secondary)' }}>
                  Page {filters.page} of {data.pages}
                </span>
                <button className="btn-secondary" disabled={filters.page === data.pages}
                  onClick={() => setFilters(f => ({ ...f, page: f.page + 1 }))}>Next →</button>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  )
}
