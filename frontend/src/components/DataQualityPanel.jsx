import { useState, useEffect } from 'react'
import { api } from '../api/client'
import ErrorState from './ErrorState'

// Checks stored by the latest pipeline run (data_quality_results table).
export default function DataQualityPanel() {
  const [run, setRun] = useState(null)
  const [error, setError] = useState(false)

  useEffect(() => {
    api.getQuality().then(({ data }) => setRun(data)).catch(() => setError(true))
  }, [])

  if (error) return <ErrorState message="Could not load data quality results." />
  if (!run) return <div className="spinner" />

  return (
    <div className="card" style={{ marginTop: '1rem' }}>
      <h3 className="card-title">Data quality, latest pipeline run</h3>
      {run.checks.length === 0 ? (
        <div style={{ color: 'var(--text-secondary)' }}>No pipeline run recorded yet.</div>
      ) : (
        <>
          <p style={{ fontSize: '0.875rem', marginBottom: 12 }}>
            {run.passed} passed, {run.failed} failed · {new Date(run.checked_at).toLocaleString()}
          </p>
          <div className="table-scroll">
            <table>
              <thead><tr><th>Check</th><th>Table</th><th>Rows checked</th><th>Rows failed</th><th>Result</th></tr></thead>
              <tbody>
                {run.checks.map((c) => (
                  <tr key={c.check_name}>
                    <td>{c.check_name.replaceAll('_', ' ')}</td>
                    <td>{c.table_name}</td>
                    <td>{c.rows_checked?.toLocaleString()}</td>
                    <td>{c.rows_failed?.toLocaleString()}</td>
                    <td><span className={`badge badge-${c.passed ? 'low' : 'critical'}`}>{c.passed ? 'pass' : 'fail'}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  )
}
