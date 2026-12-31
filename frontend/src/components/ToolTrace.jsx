// Steps the Mitigation Agent took, in order (AC-13).
export default function ToolTrace({ trace, title = 'Agent trace' }) {
  if (!trace?.length) return null
  return (
    <div>
      <strong>{title} ({trace.length} steps)</strong>
      <div style={{ marginTop: 4, maxHeight: 240, overflowY: 'auto' }}>
        {trace.map((step) => (
          <div key={step.step} style={{ padding: '4px 8px', background: 'rgba(0,0,0,0.3)', borderRadius: 4, marginBottom: 4, fontSize: '0.75rem', overflowWrap: 'anywhere' }}>
            Step {step.step} · <span style={{ color: 'var(--accent)' }}>{step.tool_calls?.[0] || `model: ${step.purpose}`}</span>
            {step.args && <span style={{ color: 'var(--text-secondary)' }}> {JSON.stringify(step.args)}</span>}
            {step.selected_by && <span style={{ color: 'var(--text-secondary)' }}> · chosen by {step.selected_by}</span>}
            {step.purpose === 'choose_tools' && <div style={{ marginTop: 2, color: 'var(--text-secondary)' }}>{step.content?.slice(0, 200)}</div>}
            {step.problems?.length > 0 && <div style={{ marginTop: 2, color: 'var(--medium)' }}>Rejected: {step.problems.join('; ')}</div>}
            {step.results?.map((r, i) => (
              <div key={i} style={{ marginTop: 2, color: 'var(--text-secondary)' }}>{r.content?.slice(0, 160)}</div>
            ))}
          </div>
        ))}
      </div>
    </div>
  )
}
