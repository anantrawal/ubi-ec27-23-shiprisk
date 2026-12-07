import { useState, useRef, useEffect } from 'react'
import { api } from '../api/client'

export default function ChatPanel({ onClose }) {
  const [messages, setMessages] = useState([
    { role: 'assistant', text: 'Hello! Ask me anything about shipment mitigations, carrier contracts, or notification procedures.' }
  ])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const bottomRef = useRef(null)

  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: 'smooth' }) }, [messages])

  const send = async () => {
    if (!input.trim() || loading) return
    const question = input.trim()
    setInput('')
    setMessages(m => [...m, { role: 'user', text: question }])
    setLoading(true)

    try {
      const { data } = await api.chat(question)
      setMessages(m => [...m, {
        role: 'assistant',
        text: data.answer,
        citations: data.citations,
      }])
    } catch (e) {
      setMessages(m => [...m, { role: 'assistant', text: '⚠️ Error contacting the AI assistant. Please try again.' }])
    } finally {
      setLoading(false)
    }
  }

  return (
    <aside style={{
      width: 380, background: 'var(--bg-secondary)', borderLeft: '1px solid var(--border)',
      display: 'flex', flexDirection: 'column', height: '100vh', position: 'sticky', top: 0,
    }}>
      {/* Header */}
      <div style={{
        padding: '1rem 1.25rem', borderBottom: '1px solid var(--border)',
        display: 'flex', justifyContent: 'space-between', alignItems: 'center',
      }}>
        <span style={{ fontWeight: 600 }}>💬 AI Assistant</span>
        <button onClick={onClose} style={{ background: 'none', color: 'var(--text-secondary)', fontSize: '1.2rem' }}>✕</button>
      </div>

      {/* Messages */}
      <div style={{ flex: 1, overflowY: 'auto', padding: '1rem', display: 'flex', flexDirection: 'column', gap: 12 }}>
        {messages.map((msg, i) => (
          <div key={i} style={{
            alignSelf: msg.role === 'user' ? 'flex-end' : 'flex-start',
            maxWidth: '90%',
          }}>
            <div style={{
              padding: '0.6rem 0.9rem',
              borderRadius: msg.role === 'user' ? '12px 12px 2px 12px' : '12px 12px 12px 2px',
              background: msg.role === 'user' ? 'var(--accent)' : 'rgba(255,255,255,0.07)',
              fontSize: '0.875rem',
              lineHeight: 1.5,
              whiteSpace: 'pre-wrap',
            }}>
              {msg.text}
            </div>
            {/* Citations */}
            {msg.citations?.length > 0 && (
              <div style={{ marginTop: 6 }}>
                {msg.citations.map((c, ci) => (
                  <div key={ci} style={{
                    fontSize: '0.7rem', color: 'var(--text-secondary)',
                    padding: '3px 8px', background: 'rgba(59,130,246,0.1)',
                    borderRadius: 4, marginBottom: 3, borderLeft: '2px solid var(--accent)',
                  }}>
                    📄 {c.doc_name}{c.section ? ` › ${c.section}` : ''}
                  </div>
                ))}
              </div>
            )}
          </div>
        ))}
        {loading && (
          <div style={{ alignSelf: 'flex-start', fontSize: '0.875rem', color: 'var(--text-secondary)' }}>
            Thinking…
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Input */}
      <div style={{ padding: '1rem', borderTop: '1px solid var(--border)', display: 'flex', gap: 8 }}>
        <input
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={e => e.key === 'Enter' && !e.shiftKey && send()}
          placeholder="Ask about mitigations, carriers…"
          style={{ flex: 1 }}
        />
        <button onClick={send} className="btn-primary" disabled={loading}>Send</button>
      </div>
    </aside>
  )
}
