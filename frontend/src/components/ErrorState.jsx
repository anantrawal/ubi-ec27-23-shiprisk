export default function ErrorState({ message, onRetry }) {
  return (
    <div className="card" role="alert" style={{ textAlign: 'center', padding: '2rem' }}>
      <div style={{ color: 'var(--danger)', marginBottom: 12 }}>{message}</div>
      {onRetry && <button className="btn-secondary" onClick={onRetry}>Try again</button>}
    </div>
  )
}
