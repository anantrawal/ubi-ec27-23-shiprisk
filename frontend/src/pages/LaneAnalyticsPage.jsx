import { useState, useEffect } from 'react'
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, Cell
} from 'recharts'
import { api } from '../api/client'
import ErrorState from '../components/ErrorState'
import DataQualityPanel from '../components/DataQualityPanel'

export default function LaneAnalyticsPage() {
  const [lanes, setLanes] = useState([])
  const [selected, setSelected] = useState(null)
  const [perf, setPerf] = useState(null)
  const [loading, setLoading] = useState(true)
  const [perfLoading, setPerfLoading] = useState(false)
  const [error, setError] = useState(false)

  useEffect(() => {
    api.getLanes().then(({ data }) => {
      setLanes(data)
      if (data.length) selectLane(data[0].lane_code)
    }).catch(() => setError(true)).finally(() => setLoading(false))
  }, [])

  const selectLane = async (code) => {
    setSelected(code)
    setPerfLoading(true)
    try {
      const { data } = await api.getLanePerformance(code)
      setPerf(data)
    } catch {
      setPerf(null)
    } finally {
      setPerfLoading(false)
    }
  }

  if (loading) return <div className="spinner" />
  if (error) return <ErrorState message="Could not load lanes. Check that the backend is running." />

  const perfChartData = perf ? [
    { name: 'On Time', value: perf.on_time_count, fill: 'var(--success)' },
    { name: 'Delayed', value: perf.delayed_count, fill: 'var(--danger)' },
  ] : []

  return (
    <div>
      <div style={{ marginBottom: '1.5rem' }}>
        <h1 style={{ fontSize: '1.5rem', fontWeight: 700 }}>Lane Analytics</h1>
        <p style={{ color: 'var(--text-secondary)', marginTop: 4 }}>Historical performance by trade lane</p>
      </div>

      <div className="grid-lanes">
        {/* Lane selector */}
        <div className="card" style={{ padding: 0, overflow: 'hidden' }}>
          <div style={{ padding: '0.75rem 1rem', borderBottom: '1px solid var(--border)', fontSize: '0.75rem', color: 'var(--text-secondary)', textTransform: 'uppercase' }}>
            Trade Lanes
          </div>
          {lanes.map(l => (
            <button key={l.id} onClick={() => selectLane(l.lane_code)}
              style={{
                width: '100%', textAlign: 'left', padding: '0.75rem 1rem',
                background: selected === l.lane_code ? 'rgba(59,130,246,0.15)' : 'transparent',
                borderLeft: selected === l.lane_code ? '3px solid var(--accent)' : '3px solid transparent',
                borderRadius: 0, color: 'var(--text-primary)', fontSize: '0.875rem',
                display: 'block', borderBottom: '1px solid var(--border)',
              }}>
              <div style={{ fontWeight: 500 }}>{l.lane_code}</div>
              <div style={{ fontSize: '0.75rem', color: 'var(--text-secondary)', marginTop: 2 }}>
                {l.origin_port} → {l.destination_port} · {l.mode}
              </div>
            </button>
          ))}
        </div>

        {/* Performance details */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
          {perfLoading ? (
            <div className="spinner" />
          ) : perf ? (
            <>
              {/* Metric cards */}
              <div className="grid-metrics">
                {[
                  { label: 'Total Shipments', value: perf.total_shipments.toLocaleString() },
                  { label: 'On-Time Rate', value: `${perf.on_time_rate.toFixed(1)}%`, color: perf.on_time_rate >= 80 ? 'var(--success)' : 'var(--warning)' },
                  { label: 'Avg Delay', value: `${perf.avg_delay_days?.toFixed(1) ?? '—'} days` },
                  { label: 'P95 Delay', value: `${perf.p95_delay_days?.toFixed(1) ?? '—'} days` },
                ].map(({ label, value, color }) => (
                  <div key={label} className="card">
                    <div style={{ fontSize: '0.7rem', color: 'var(--text-secondary)', textTransform: 'uppercase', marginBottom: 4 }}>{label}</div>
                    <div style={{ fontSize: '1.5rem', fontWeight: 700, color: color || 'var(--text-primary)' }}>{value}</div>
                  </div>
                ))}
              </div>

              {/* On-time vs Delayed bar chart */}
              <div className="card">
                <h3 style={{ marginBottom: '1rem', fontSize: '0.875rem', color: 'var(--text-secondary)', textTransform: 'uppercase' }}>
                  On-Time vs Delayed — {perf.lane_code}
                </h3>
                <ResponsiveContainer width="100%" height={200}>
                  <BarChart data={perfChartData} barSize={60}>
                    <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" />
                    <XAxis dataKey="name" tick={{ fill: 'var(--text-secondary)', fontSize: 12 }} />
                    <YAxis tick={{ fill: 'var(--text-secondary)', fontSize: 12 }} />
                    <Tooltip
                      contentStyle={{ background: 'var(--bg-secondary)', border: '1px solid var(--border)', borderRadius: 6 }}
                      labelStyle={{ color: 'var(--text-primary)' }}
                    />
                    <Bar dataKey="value" radius={[4, 4, 0, 0]}>
                      {perfChartData.map((entry, i) => <Cell key={i} fill={entry.fill} />)}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>

              {/* Lane details table */}
              <div className="card">
                <h3 style={{ marginBottom: '1rem', fontSize: '0.875rem', color: 'var(--text-secondary)', textTransform: 'uppercase' }}>Lane Details</h3>
                <table>
                  <tbody>
                    {[
                      ['Lane Code', perf.lane_code],
                      ['Origin', perf.origin_port],
                      ['Destination', perf.destination_port],
                      ['Mode', perf.mode],
                      ['Data As Of', new Date(perf.computed_date).toLocaleDateString()],
                    ].map(([k, v]) => (
                      <tr key={k}>
                        <td style={{ color: 'var(--text-secondary)', width: 160 }}>{k}</td>
                        <td style={{ fontWeight: 500, textTransform: 'capitalize' }}>{v}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          ) : (
            <div className="card" style={{ color: 'var(--text-secondary)' }}>
              No performance data for this lane yet
            </div>
          )}
        </div>
      </div>

      <DataQualityPanel />
    </div>
  )
}
