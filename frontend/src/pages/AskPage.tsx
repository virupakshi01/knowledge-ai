import { ArrowRight, Lock, Search, Upload } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import { api, errorMessage } from '../api'
import { isAdmin, useAuth } from '../auth/auth-context'
import { FileIcon } from '../components/DocumentBits'
import { formatDate } from '../format'
import type { DocumentItem } from '../types'

const EXAMPLES = [
  'How many vacation days do I get?',
  'How do I submit an expense claim?',
  'What should I do on my first day?',
]

function greeting(): string {
  const hour = new Date().getHours()
  return hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening'
}

// The home page: one big question box. The first question starts an "Ask the company"
// conversation, then the chat page answers it.
export function AskPage() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const inputRef = useRef<HTMLInputElement>(null)
  const [question, setQuestion] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [documents, setDocuments] = useState<DocumentItem[] | null>(null)

  useEffect(() => {
    let ignore = false
    api
      .listDocuments()
      .then((docs) => {
        if (!ignore) setDocuments(docs)
      })
      .catch(() => {
        if (!ignore) setDocuments([]) // the counts are a nice-to-have
      })
    return () => {
      ignore = true
    }
  }, [])

  // Ctrl+K while already on this page (sent by the layout).
  useEffect(() => {
    const focus = () => inputRef.current?.focus()
    window.addEventListener('focus-ask', focus)
    return () => window.removeEventListener('focus-ask', focus)
  }, [])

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

  const searchable = documents?.filter((d) => d.status === 'ready' && d.chunk_count > 0) ?? []
  const recent = [...searchable]
    .sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at))
    .slice(0, 3)
  const firstName = user?.full_name.split(' ')[0] ?? ''

  return (
    <section className="home">
      <h1>
        {greeting()}, {firstName}
      </h1>
      <p className="muted home-subtitle">What do you want to know?</p>

      <form className="home-search" onSubmit={handleSubmit}>
        <Search size={20} aria-hidden="true" className="muted" />
        <input
          ref={inputRef}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder="Ask about policies, processes, benefits…"
          aria-label="Your question"
          maxLength={4000}
          autoFocus
          disabled={busy}
        />
        <kbd className="hide-mobile">Ctrl K</kbd>
        <button type="submit" disabled={busy || !question.trim()}>
          {busy ? 'Asking…' : 'Ask'}
        </button>
      </form>
      {error && <p className="error">{error}</p>}

      <div className="pill-row">
        {EXAMPLES.map((example) => (
          <button key={example} type="button" className="pill" onClick={() => start(example)}>
            {example}
          </button>
        ))}
      </div>

      {documents !== null && (
        <p className="home-scope muted small">
          {searchable.length > 0 ? (
            <>
              <Lock size={13} aria-hidden="true" /> Searching {searchable.length} document
              {searchable.length === 1 ? '' : 's'} you have access to
            </>
          ) : isAdmin(user) ? (
            <>
              No searchable documents yet. <Link to="/upload">Upload one</Link> to get started.
            </>
          ) : (
            'No searchable documents yet. Ask an admin to upload some.'
          )}
        </p>
      )}

      {recent.length > 0 && (
        <div className="home-recent">
          <div className="section-title">
            <span>Recently updated</span>
            <Link to="/documents" className="small">
              All documents <ArrowRight size={13} aria-hidden="true" />
            </Link>
          </div>
          <div className="mini-cards">
            {recent.map((doc) => (
              <Link key={doc.id} to={`/documents?open=${doc.id}`} className="mini-card">
                <FileIcon doc={doc} />
                <span>
                  <strong>{doc.title}</strong>
                  <span className="muted small">Updated {formatDate(doc.updated_at)}</span>
                </span>
              </Link>
            ))}
          </div>
        </div>
      )}

      {documents !== null && searchable.length === 0 && isAdmin(user) && (
        <Link to="/upload" className="button secondary home-upload">
          <Upload size={16} aria-hidden="true" /> Upload a document
        </Link>
      )}
    </section>
  )
}
