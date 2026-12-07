import { useState, useEffect } from 'react'
import { api } from '../api/client'
import { useAuth } from '../context/AuthContext'

const STATUS_COLORS = {
  pending: 'var(--warning)',
  approved: 'var(--success)',
  rejected: 'var(--danger)',
  executed: 'var(--accent)',
}

export default function MitigationApprovalPage() {
  const { user } = useAuth()
  const [mitigations, setMitigations] = useState([])
  const [loading, setLoading] = useState(true)
  const [filter, setFilter] = useState('pending')
  const [acting, setActing] = useState(null)
  const [expanded, setExpanded] = useState(null)

  const fetchMitigations = async () => {
    setLoading(true)
    try {
      const { data } = await api.listMitigations(filter || null)
      setMitigations(data)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { fetchMitigations() }, [filter])

  const handleDecision = async (id, approved) => {
    setActing(id)
    try {
      await api.approve(id, approved)
      await fetchMitigations()
    } catch (e) {
      alert('Error: ' + (e.response?.data?.detail || e.message))
    } finally {
      setActing(null)
    }
  }

  if (user?.role !== 'lead') {
    return (
      <div className="card" style={{ textAlign: 'center', padding: '3rem', color: 'var(--text-secondary)' }}>
        <div style={{ fontSize: '2rem', marginBottom: 12 }}>🔒</div>
        <div>This page is only accessible to Control Tower Leads.</div>
      </div>
    )
  }

  return (
    <div>
      <div style={{ marginBottom: '1.5rem' }}>
        <h1 style={{ fontSize: '1.5rem', fontWeight: 700 }}>Mitigation Approvals</h1>
        <p style={{ color: 'var(--text-secondary)', marginTop: 4 }}>
          Review and approve AI-recommended mitigation actions
        </p>
      </div>

      {/* Filter tabs */}
      <div style={{ display: 'flex', gap: 8, marginBottom: '1rem' }}>
        {['pending', 'approved', 'rejected', ''].map(s => (
          <button key={s} onClick={() => setFilter(s)}
            className={filter === s ? 'btn-primary' : 'btn-secondary'}
            style={{ textTransform: 'capitalize' }}>
            {s || 'All'}
          </button>
        ))}
      </div>

      {loading ? (
        <div className="spinner" />
      ) : mitigations.length === 0 ? (
        <div className="card" style={{ textAlign: 'center', color: 'var(--text-secondary)', padding: '3rem' }}>
          No {filter} mitigations found
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
          {mitigations.map(m => (
            <div key={m.id} className="card">
              {/* Header row */}
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 8 }}>
                <div style={{ display: 'flex', gap: 12, alignItems: 'center' }}>
                  <span style={{ fontWeight: 600 }}>Mitigation #{m.id}</span>
                  <span style={{
                    padding: '2px 10px', borderRadius: 999, fontSize: '0.75rem', fontWeight: 600,
                    textTransform: 'capitalize',
                    background: `${STATUS_COLORS[m.status]}22`,
                    color: STATUS_COLORS[m.status],
                  }}>
                    {m.status}
                  </span>
                  <span style={{ fontSize: '0.8rem', color: 'var(--text-secondary)', textTransform: 'capitalize' }}>
                    {m.action_type?.replace('_', ' ')}
                  </span>
                </div>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                  <span style={{ fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
                    {new Date(m.created_at).toLocaleString()}
                  </span>
                  <button className="btn-secondary" onClick={() => setExpanded(expanded === m.id ? null : m.id)}
                    style={{ padding: '4px 10px', fontSize: '0.75rem' }}>
                    {expanded === m.id ? 'Hide' : 'View details'}
                  </button>
                </div>
              </div>

              {/* Recommendation preview */}
              <div style={{ marginTop: 10, fontSize: '0.875rem', color: 'var(--text-secondary)', lineHeight: 1.5 }}>
                {m.recommendation?.slice(0, 180)}…
              </div>

              {/* Expanded details */}
              {expanded === m.id && (
                <div style={{ marginTop: 12, padding: 12, background: 'rgba(255,255,255,0.03)', borderRadius: 'var(--radius)', fontSize: '0.8rem' }}>
                  <div style={{ marginBottom: 8 }}>
                    <strong>Full Recommendation:</strong>
                    <div style={{ marginTop: 4, whiteSpace: 'pre-wrap', color: 'var(--text-secondary)', lineHeight: 1.6 }}>{m.recommendation}</div>
                  </div>
                  {m.expected_impact && (
                    <div style={{ marginBottom: 8 }}>
                      <strong>Expected Impact:</strong>
                      <div style={{ color: 'var(--text-secondary)', marginTop: 4 }}>{m.expected_impact}</div>
                    </div>
                  )}
                  {m.tool_trace && (
                    <div>
                      <strong>Agent Tool Trace ({m.tool_trace.length} steps):</strong>
                      <div style={{ marginTop: 4, maxHeight: 200, overflowY: 'auto' }}>
                        {m.tool_trace.map((step, i) => (
                          <div key={i} style={{ padding: '4px 8px', background: 'rgba(0,0,0,0.3)', borderRadius: 4, marginBottom: 4, fontSize: '0.75rem' }}>
                            Step {step.step} · {step.type}
                            {step.tool_calls?.length > 0 && <span style={{ color: 'var(--accent)' }}> → {step.tool_calls.join(', ')}</span>}
                            {step.results?.map((r, ri) => (
                              <div key={ri} style={{ marginTop: 2, color: 'var(--text-secondary)' }}>
                                {r.tool}: {r.content?.slice(0, 100)}
                              </div>
                            ))}
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}

              {/* Action buttons — only for pending */}
              {m.status === 'pending' && (
                <div style={{ display: 'flex', gap: 8, marginTop: 14 }}>
                  <button
                    className="btn-primary"
                    disabled={acting === m.id}
                    onClick={() => handleDecision(m.id, true)}
                    style={{ flex: 1, padding: '0.6rem' }}
                  >
                    {acting === m.id ? '…' : '✅ Approve'}
                  </button>
                  <button
                    className="btn-danger"
                    disabled={acting === m.id}
                    onClick={() => handleDecision(m.id, false)}
                    style={{ flex: 1, padding: '0.6rem' }}
                  >
                    {acting === m.id ? '…' : '❌ Reject'}
                  </button>
                </div>
              )}

              {m.reviewed_at && (
                <div style={{ marginTop: 10, fontSize: '0.75rem', color: 'var(--text-secondary)' }}>
                  Reviewed {new Date(m.reviewed_at).toLocaleString()}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
