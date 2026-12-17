import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { Link, useParams } from 'react-router'
import { api, errorMessage } from '../api'
import type { ChatMessageItem, ConversationDetail } from '../types'

const STOPPED_NOTE = '\n\n(Answer stopped)'
const TRUNCATED_NOTE = '\n\n(Answer cut off: it reached the length limit.)'

const STARTER_QUESTIONS = [
  'Summarize this document in a few bullet points.',
  'What are the most important rules or deadlines?',
  'Who is this document for?',
]

function newMessage(role: ChatMessageItem['role'], content: string, id?: string): ChatMessageItem {
  return { id: id ?? `local-${Date.now()}`, role, content, created_at: new Date().toISOString() }
}

export function ChatPage() {
  const { conversationId } = useParams()
  const [conversation, setConversation] = useState<ConversationDetail | null>(null)
  const [messages, setMessages] = useState<ChatMessageItem[]>([])
  const [draft, setDraft] = useState('')
  // The answer currently streaming in; null when no answer is in progress.
  const [streaming, setStreaming] = useState<string | null>(null)
  const [error, setError] = useState('')
  const abortRef = useRef<AbortController | null>(null)
  const bottomRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!conversationId) return
    let ignore = false
    api
      .getConversation(conversationId)
      .then((detail) => {
        if (ignore) return
        setConversation(detail)
        setMessages(detail.messages)
      })
      .catch((err) => {
        if (!ignore) setError(errorMessage(err))
      })
    return () => {
      ignore = true
      abortRef.current?.abort() // leaving the page stops an answer in progress
    }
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
    const removeQuestion = () =>
      setMessages((current) => current.filter((m) => m.id !== questionMessage.id))

    try {
      await api.sendMessage(
        conversationId,
        question,
        (event) => {
          if (event.type === 'delta') {
            answer += event.text
            setStreaming(answer)
          } else if (event.type === 'done') {
            const content = answer.trim() + (event.truncated ? TRUNCATED_NOTE : '')
            setMessages((current) => [...current, newMessage('assistant', content, event.message_id)])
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
          setMessages((current) => [...current, newMessage('assistant', answer.trim() + STOPPED_NOTE)])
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

  return (
    <section className="chat">
      <div className="chat-header">
        <Link to="/chats" className="muted small">
          ← All chats
        </Link>
        <h1>{conversation.document_title}</h1>
      </div>

      <div className="chat-messages">
        {messages.length === 0 && streaming === null && (
          <div className="chat-empty">
            <p className="muted">Ask anything about this document. Answers come only from its text.</p>
            <div className="starters">
              {STARTER_QUESTIONS.map((question) => (
                <button key={question} type="button" className="secondary" onClick={() => ask(question)}>
                  {question}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((message) => (
          <div key={message.id} className={`bubble ${message.role}`}>
            {message.content}
          </div>
        ))}

        {streaming !== null && (
          <div className="bubble assistant">
            {streaming || <span className="muted">Thinking…</span>}
            <span className="cursor" aria-hidden="true" />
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
          placeholder="Ask a question about this document…"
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
