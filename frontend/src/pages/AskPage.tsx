import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { api, errorMessage } from '../api'

const EXAMPLES = [
  'How many vacation days do I get?',
  'How do I submit an expense claim?',
  'What should I do on my first day?',
]

// "Ask the company": the first question starts a conversation, then the chat page answers it.
export function AskPage() {
  const navigate = useNavigate()
  const [question, setQuestion] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function start(text: string) {
    if (!text || busy) return
    setBusy(true)
    setError('')
    try {
      const conversation = await api.createConversation(null)
      // The chat page sees `ask` and sends it as the first question.
      navigate(`/chats/${conversation.id}`, { state: { ask: text } })
    } catch (err) {
      setError(errorMessage(err))
      setBusy(false)
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void start(question.trim())
  }

  return (
    <section className="ask">
      <h1>Ask the company</h1>
      <p className="muted">
        Answers come from every document you have access to, with the sources they're based on.
      </p>

      <form className="ask-form" onSubmit={handleSubmit}>
        <input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Type a question…"
          maxLength={4000}
          autoFocus
          disabled={busy}
        />
        <button type="submit" disabled={busy || !question.trim()}>
          Ask
        </button>
      </form>
      {error && <p className="error">{error}</p>}

      <div className="starters">
        {EXAMPLES.map((example) => (
          <button key={example} type="button" className="secondary" onClick={() => start(example)}>
            {example}
          </button>
        ))}
      </div>
    </section>
  )
}
