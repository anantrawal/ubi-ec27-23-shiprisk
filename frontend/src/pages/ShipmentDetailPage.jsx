import { useState, useEffect } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { api } from '../api/client'
import { useAuth } from '../context/AuthContext'
import ErrorState from '../components/ErrorState'
import ToolTrace from '../components/ToolTrace'

const FACTORS = [
  ['lane_history', 'Lane history', 40],
  ['active_disruption', 'Active disruption on route', 30],
  ['observed_delay', 'Delay observed so far', 20],
  ['disruption_severity', 'Disruption severity', 10],
]

function ScoreFactors({ factors }) {
  if (!factors) return null
  return (
    <div style={{ marginTop: '1rem' }}>
      {FACTORS.map(([key, label, max]) => (
        <div key={key} style={{ marginBottom: 8, fontSize: '0.75rem' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between' }}>
            <span>{label}</span><span>{(factors[key] ?? 0).toFixed(1)} / {max}</span>
          </div>
          <div style={{ height: 6, background: 'var(--bg-primary)', borderRadius: 3, marginTop: 3 }}>
            <div style={{ width: `${((factors[key] ?? 0) / max) * 100}%`, height: '100%', background: 'var(--accent)', borderRadius: 3 }} />
          </div>
        </div>
      ))}
    </div>
  )
}

function MilestoneTimeline({ milestones }) {
  const sorted = [...milestones].sort((a, b) => new Date(a.planned_time) - new Date(b.planned_time))
  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 0 }}>
      {sorted.map((m, i) => {
        const done = !!m.actual_time
        const late = done && new Date(m.actual_time) > new Date(m.planned_time)
        return (
          <div key={m.id} style={{ display: 'flex', gap: 16 }}>
            {/* Timeline column */}
            <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', width: 32 }}>
              <div style={{
                width: 14, height: 14, borderRadius: '50%', flexShrink: 0,
                background: done ? (late ? 'var(--warning)' : 'var(--success)') : 'var(--border)',
                border: '2px solid',
                borderColor: done ? (late ? 'var(--warning)' : 'var(--success)') : 'var(--text-secondary)',
                marginTop: 6,
              }} />
              {i < sorted.length - 1 && (
                <div style={{ width: 2, flex: 1, background: 'var(--border)', minHeight: 24 }} />
              )}
            </div>
            {/* Content */}
            <div style={{ paddingBottom: 20 }}>
              <div style={{ fontWeight: 500, fontSize: '0.875rem' }}>{m.event_name}</div>
              <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)', marginTop: 2 }}>
                Planned: {new Date(m.planned_time).toLocaleString()}
              </div>
              {m.actual_time && (
                <div style={{ fontSize: '0.75rem', color: late ? 'var(--warning)' : 'var(--success)', marginTop: 2 }}>
                  Actual: {new Date(m.actual_time).toLocaleString()} {late ? '⚠ Late' : '✓ On time'}
                </div>
              )}
              {m.location && <div style={{ fontSize: '0.7rem', color: 'var(--text-secondary)', marginTop: 2 }}>📍 {m.location}</div>}
            </div>
          </div>
        )
      })}
    </div>
  )
}

export default function ShipmentDetailPage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const { user } = useAuth()
  const [shipment, setShipment] = useState(null)
  const [loading, setLoading] = useState(true)
  const [recommending, setRecommending] = useState(false)
  const [mitResult, setMitResult] = useState(null)
  const [error, setError] = useState('')
  const [agentError, setAgentError] = useState('')

  useEffect(() => {
    api.getShipment(id)
      .then(({ data }) => setShipment(data))
      .catch((e) => setError(e.response?.status === 404 ? 'Shipment not found.' : 'Could not load this shipment.'))
      .finally(() => setLoading(false))
  }, [id])

  const handleRecommend = async () => {
    setRecommending(true)
    setMitResult(null)
    setAgentError('')
    try {
      const { data } = await api.recommend(id)
      setMitResult(data)
    } catch (e) {
      setAgentError(e.response?.data?.detail || e.message)
    } finally {
      setRecommending(false)
    }
  }

  if (loading) return <div className="spinner" />
  if (error) return <ErrorState message={error} />
  if (!shipment) return null

  const rs = shipment.risk_score
  const riskColor = { critical: 'var(--danger)', high: 'var(--high)', medium: 'var(--medium)', low: 'var(--low)' }[rs?.risk_level] || 'var(--text-secondary)'

  return (
    <div>
      <div style={{ display: 'flex', gap: 12, alignItems: 'center', marginBottom: '1.5rem' }}>
        <button className="btn-secondary" onClick={() => navigate(-1)}>← Back</button>
        <h1 style={{ fontSize: '1.4rem', fontWeight: 700 }}>{shipment.shipment_id}</h1>
        {rs && <span className={`badge badge-${rs.risk_level}`}>{rs.risk_level}</span>}
      </div>

      <div className="grid-2">
        {/* Overview card */}
        <div className="card">
          <h3 style={{ marginBottom: '1rem', fontSize: '0.875rem', color: 'var(--text-secondary)', textTransform: 'uppercase' }}>Overview</h3>
          {[
            ['Carrier', shipment.carrier],
            ['Mode', shipment.mode],
            ['Status', shipment.status],
            ['Cargo', shipment.cargo_type || '—'],
            ['Customer', shipment.customer_id || '—'],
            ['Lane', `${shipment.lane?.origin_port} → ${shipment.lane?.destination_port}`],
            ['Planned Arrival', new Date(shipment.planned_arrival).toLocaleString()],
            ['Actual Arrival', shipment.actual_arrival ? new Date(shipment.actual_arrival).toLocaleString() : 'Pending'],
          ].map(([k, v]) => (
            <div key={k} style={{ display: 'flex', justifyContent: 'space-between', padding: '0.4rem 0', borderBottom: '1px solid var(--border)', fontSize: '0.875rem' }}>
              <span style={{ color: 'var(--text-secondary)' }}>{k}</span>
              <span style={{ fontWeight: 500, textTransform: 'capitalize' }}>{v}</span>
            </div>
          ))}
        </div>

        {/* Risk card */}
        <div className="card">
          <h3 style={{ marginBottom: '1rem', fontSize: '0.875rem', color: 'var(--text-secondary)', textTransform: 'uppercase' }}>Risk Assessment</h3>
          {rs ? (
            <>
              <div style={{ textAlign: 'center', margin: '1rem 0' }}>
                <div style={{ fontSize: '3.5rem', fontWeight: 800, color: riskColor }}>{rs.score.toFixed(1)}</div>
                <div style={{ fontSize: '0.875rem', color: 'var(--text-secondary)', marginTop: 4 }}>Risk Score (0–100)</div>
                <div style={{ marginTop: 8 }}><span className={`badge badge-${rs.risk_level}`}>{rs.risk_level}</span></div>
              </div>
              <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)', textAlign: 'center' }}>
                Computed {new Date(rs.computed_at).toLocaleDateString()}
              </div>
              <ScoreFactors factors={rs.contributing_factors} />
            </>
          ) : (
            <div style={{ color: 'var(--text-secondary)' }}>No risk score available</div>
          )}

          <div style={{ marginTop: '1.5rem' }}>
            <button
              className="btn-primary"
              style={{ width: '100%' }}
              onClick={handleRecommend}
              disabled={recommending}
            >
              {recommending ? '🤖 Agent running…' : '🤖 Get AI Mitigation'}
            </button>
          </div>

          {agentError && (
            <div role="alert" style={{ marginTop: 12, color: 'var(--danger)', fontSize: '0.8rem' }}>{agentError}</div>
          )}

          {mitResult && (
            <div style={{ marginTop: '1rem', padding: '0.75rem', background: 'rgba(59,130,246,0.1)', borderRadius: 'var(--radius)', fontSize: '0.8rem' }}>
              <div style={{ fontWeight: 600, marginBottom: 6 }}>Agent Recommendation (Pending Lead Approval)</div>
              <div style={{ color: 'var(--text-secondary)', marginBottom: 4 }}>
                Action: <strong style={{ color: 'var(--text-primary)', textTransform: 'capitalize' }}>{mitResult.action_type}</strong>
              </div>
              <div style={{ lineHeight: 1.5, whiteSpace: 'pre-wrap', marginBottom: 10 }}>{mitResult.recommendation}</div>
              <ToolTrace trace={mitResult.tool_trace} />
              {user?.role === 'lead' && (
                <div style={{ marginTop: 8 }}>
                  <a href="/approvals" style={{ color: 'var(--accent)', fontSize: '0.8rem' }}>→ Go to Approvals to review</a>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Milestones */}
      <div className="card">
        <h3 style={{ marginBottom: '1.25rem', fontSize: '0.875rem', color: 'var(--text-secondary)', textTransform: 'uppercase' }}>
          Shipment Timeline
        </h3>
        {shipment.milestones?.length > 0
          ? <MilestoneTimeline milestones={shipment.milestones} />
          : <div style={{ color: 'var(--text-secondary)' }}>No milestones recorded</div>
        }
      </div>
    </div>
  )
}
