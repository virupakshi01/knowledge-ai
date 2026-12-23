import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router'
import { api, errorMessage } from '../api'
import type { ChatMessageItem, ConversationDetail, Feedback, Source } from '../types'

const STOPPED_NOTE = '\n\n(Answer stopped)'
const TRUNCATED_NOTE = '\n\n(Answer cut off: it reached the length limit.)'

const STARTER_QUESTIONS = [
  'Summarize this document in a few bullet points.',
  'What are the most important rules or deadlines?',
  'Who is this document for?',
]

function newMessage(
  role: ChatMessageItem['role'],
  content: string,
  extra: Partial<ChatMessageItem> = {},
): ChatMessageItem {
  return {
    id: `local-${Date.now()}`,
    role,
    content,
    created_at: new Date().toISOString(),
    ...extra,
  }
}

// The documents an answer cites, e.g. "[1] Employee Handbook · Leave › Annual leave".
function SourceList({ sources }: { sources: Source[] }) {
  const cited = sources.filter((s) => s.cited)
  if (cited.length === 0) return null
  return (
    <div className="sources">
      <span className="muted small">Sources</span>
      <ol>
        {cited.map((source) => (
          <li key={source.number} title={`Match: ${Math.round(source.similarity * 100)}%`}>
            <span className="source-number">{source.number}</span>
            <strong>{source.document_title}</strong>
            {source.section && <span className="muted"> · {source.section}</span>}
          </li>
        ))}
      </ol>
    </div>
  )
}

function FeedbackButtons({
  message,
  onRate,
}: {
  message: ChatMessageItem
  onRate: (rating: Feedback | null) => void
}) {
  if (message.id.startsWith('local-')) return null // not saved on the server
  const rate = (rating: Feedback) => onRate(message.feedback === rating ? null : rating)
  return (
    <div className="feedback">
      <button
        type="button"
        className={message.feedback === 'up' ? 'active' : ''}
        aria-label="Helpful"
        aria-pressed={message.feedback === 'up'}
        onClick={() => rate('up')}
      >
        👍
      </button>
      <button
        type="button"
        className={message.feedback === 'down' ? 'active' : ''}
        aria-label="Not helpful"
        aria-pressed={message.feedback === 'down'}
        onClick={() => rate('down')}
      >
        👎
      </button>
    </div>
  )
}

export function ChatPage() {
  const { conversationId } = useParams()
  const location = useLocation()
  const navigate = useNavigate()
  const [conversation, setConversation] = useState<ConversationDetail | null>(null)
  const [messages, setMessages] = useState<ChatMessageItem[]>([])
  const [draft, setDraft] = useState('')
  // The answer currently streaming in; null when no answer is in progress.
  const [streaming, setStreaming] = useState<string | null>(null)
  const [error, setError] = useState('')
  const abortRef = useRef<AbortController | null>(null)
  const bottomRef = useRef<HTMLDivElement>(null)
  // Coming from "Ask the company": the question typed there, sent once the chat loads.
  const pendingAskRef = useRef((location.state as { ask?: string } | null)?.ask ?? null)

  const askCompany = conversation !== null && conversation.document_id === null

  useEffect(() => {
    if (!conversationId) return
    let ignore = false
    api
      .getConversation(conversationId)
      .then((detail) => {
        if (ignore) return
        setConversation(detail)
        setMessages(detail.messages)
        const pending = pendingAskRef.current
        if (pending && detail.messages.length === 0) {
          pendingAskRef.current = null
          navigate('.', { replace: true, state: null }) // a page refresh won't ask again
          void ask(pending)
        }
      })
      .catch((err) => {
        if (!ignore) setError(errorMessage(err))
      })
    return () => {
      ignore = true
      abortRef.current?.abort() // leaving the page stops an answer in progress
    }
    // Load only when the conversation changes, not whenever `ask` or `navigate` are recreated.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conversationId])

  // Keep the newest text in view as messages and streamed words arrive.
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: 'end' })
  }, [messages, streaming])

  async function ask(question: string) {
    if (!conversationId || !question || streaming !== null) return
    setDraft('')
    setError('')
    const questionMessage = newMessage('user', question)
    setMessages((current) => [...current, questionMessage])
    setStreaming('')

    const controller = new AbortController()
    abortRef.current = controller
    let answer = ''
    let sources: Source[] = []
    const removeQuestion = () =>
      setMessages((current) => current.filter((m) => m.id !== questionMessage.id))

    try {
      await api.sendMessage(
        conversationId,
        question,
        (event) => {
          if (event.type === 'sources') {
            sources = event.sources
          } else if (event.type === 'delta') {
            answer += event.text
            setStreaming(answer)
          } else if (event.type === 'done') {
            const content = answer.trim() + (event.truncated ? TRUNCATED_NOTE : '')
            const extra = {
              id: event.message_id,
              sources: event.sources ?? null,
              follow_ups: event.follow_ups ?? null,
            }
            setMessages((current) => [...current, newMessage('assistant', content, extra)])
          } else if (event.type === 'error') {
            // The server removed the question; put it back in the box so they can retry.
            removeQuestion()
            setDraft(question)
            setError(event.message)
          }
        },
        controller.signal,
      )
    } catch (err) {
      if (controller.signal.aborted) {
        // Stopped: keep what was already shown (the server saves the same).
        if (answer) {
          const content = answer.trim() + STOPPED_NOTE
          const cited = sources.map((s) => ({ ...s, cited: answer.includes(`[${s.number}]`) }))
          setMessages((current) => [...current, newMessage('assistant', content, { sources: cited })])
        } else {
          removeQuestion()
        }
      } else {
        removeQuestion()
        setDraft(question)
        setError(errorMessage(err))
      }
    } finally {
      setStreaming(null)
      abortRef.current = null
    }
  }

  async function rate(message: ChatMessageItem, rating: Feedback | null) {
    if (!conversationId) return
    try {
      const saved = await api.setFeedback(conversationId, message.id, rating)
      setMessages((current) =>
        current.map((m) => (m.id === message.id ? { ...m, feedback: saved.feedback } : m)),
      )
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    void ask(draft.trim())
  }

  // Enter sends; Shift+Enter makes a new line.
  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault()
      event.currentTarget.form?.requestSubmit()
    }
  }

  if (!conversation) {
    return error ? <p className="error">{error}</p> : <p className="muted">Loading…</p>
  }

  const lastMessage = messages.at(-1)

  return (
    <section className="chat">
      <div className="chat-header">
        <Link to="/chats" className="muted small">
          ← All chats
        </Link>
        <h1>{conversation.document_title ?? 'Ask the company'}</h1>
      </div>

      <div className="chat-messages">
        {messages.length === 0 && streaming === null && (
          <div className="chat-empty">
            {askCompany ? (
              <p className="muted">
                Ask anything. Answers come from all the documents you have access to.
              </p>
            ) : (
              <>
                <p className="muted">
                  Ask anything about this document. Answers come only from its text.
                </p>
                <div className="starters">
                  {STARTER_QUESTIONS.map((question) => (
                    <button
                      key={question}
                      type="button"
                      className="secondary"
                      onClick={() => ask(question)}
                    >
                      {question}
                    </button>
                  ))}
                </div>
              </>
            )}
          </div>
        )}

        {messages.map((message) => (
          <div key={message.id} className={`bubble ${message.role}`}>
            {message.content}
            {message.role === 'assistant' && (
              <>
                {message.sources && <SourceList sources={message.sources} />}
                <FeedbackButtons message={message} onRate={(rating) => rate(message, rating)} />
              </>
            )}
          </div>
        ))}

        {streaming !== null && (
          <div className="bubble assistant">
            {streaming || (
              <span className="muted">{askCompany ? 'Searching documents…' : 'Thinking…'}</span>
            )}
            <span className="cursor" aria-hidden="true" />
          </div>
        )}

        {streaming === null && lastMessage?.follow_ups && lastMessage.follow_ups.length > 0 && (
          <div className="starters follow-ups">
            {lastMessage.follow_ups.map((question) => (
              <button key={question} type="button" className="secondary" onClick={() => ask(question)}>
                {question}
              </button>
            ))}
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {error && <p className="error">{error}</p>}

      <form className="chat-input" onSubmit={handleSubmit}>
        <textarea
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder={askCompany ? 'Ask a follow-up question…' : 'Ask a question about this document…'}
          rows={2}
          maxLength={4000}
          disabled={streaming !== null}
        />
        {streaming !== null ? (
          <button type="button" className="secondary" onClick={() => abortRef.current?.abort()}>
            Stop
          </button>
        ) : (
          <button type="submit" disabled={!draft.trim()}>
            Send
          </button>
        )}
      </form>
    </section>
  )
}
