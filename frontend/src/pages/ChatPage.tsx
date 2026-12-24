import {
  ArrowLeft,
  ArrowUp,
  Check,
  Copy,
  CornerDownRight,
  LoaderCircle,
  SearchX,
  Sparkles,
  Square,
  ThumbsDown,
  ThumbsUp,
} from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router'
import { api, errorMessage } from '../api'
import { AnswerBody } from '../components/AnswerBody'
import { SourcesPanel } from '../components/SourcesPanel'
import type { ChatMessageItem, ConversationDetail, Feedback, Source } from '../types'

const STOPPED_NOTE = '\n\n(Answer stopped)'
const TRUNCATED_NOTE = '\n\n(Answer cut off: it reached the length limit.)'
const NOT_FOUND_PREFIX = "I couldn't find this"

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

const citedSources = (message: ChatMessageItem | undefined) =>
  message?.sources?.filter((s) => s.cited) ?? []

// Copy, and thumbs up / down (only for answers saved on the server).
function AnswerActions({
  message,
  onRate,
}: {
  message: ChatMessageItem
  onRate: (rating: Feedback | null) => void
}) {
  const [copied, setCopied] = useState(false)
  const saved = !message.id.startsWith('local-')
  const rate = (rating: Feedback) => onRate(message.feedback === rating ? null : rating)

  async function copy() {
    await navigator.clipboard.writeText(message.content)
    setCopied(true)
    setTimeout(() => setCopied(false), 1500)
  }

  return (
    <div className="answer-actions">
      {saved && (
        <>
          <span className="muted small">Helpful?</span>
          <button
            type="button"
            className={`icon-button${message.feedback === 'up' ? ' active' : ''}`}
            aria-label="Helpful"
            aria-pressed={message.feedback === 'up'}
            onClick={() => rate('up')}
          >
            <ThumbsUp size={15} />
          </button>
          <button
            type="button"
            className={`icon-button${message.feedback === 'down' ? ' active' : ''}`}
            aria-label="Not helpful"
            aria-pressed={message.feedback === 'down'}
            onClick={() => rate('down')}
          >
            <ThumbsDown size={15} />
          </button>
        </>
      )}
      <button type="button" className="icon-button" onClick={copy}>
        {copied ? <Check size={15} /> : <Copy size={15} />}
        <span>{copied ? 'Copied' : 'Copy'}</span>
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
  // Sources found for the answer that is streaming (null until the search is done).
  const [liveSources, setLiveSources] = useState<Source[] | null>(null)
  // Which answer's sources the panel shows (null = the latest), and the highlighted card.
  const [selected, setSelected] = useState<{ messageId: string | null; number: number | null }>({
    messageId: null,
    number: null,
  })
  const [error, setError] = useState('')
  const abortRef = useRef<AbortController | null>(null)
  const bottomRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)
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
    setLiveSources(null)
    setSelected({ messageId: null, number: null }) // the panel follows the new answer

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
            setLiveSources(event.sources)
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
            // The sidebar's recent list: a first question renames the chat.
            window.dispatchEvent(new Event('conversations-changed'))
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
      setLiveSources(null)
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

  // "Rephrase" on a not-found answer: put the question back in the box to edit.
  function rephrase(question: string) {
    setDraft(question)
    inputRef.current?.focus()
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
  const answers = messages.filter((m) => m.role === 'assistant')
  const panelMessage =
    answers.find((m) => m.id === selected.messageId) ??
    [...answers].reverse().find((m) => m.sources && m.sources.length > 0)
  const panelSources = streaming !== null && liveSources ? liveSources : citedSources(panelMessage)
  const panelTitle =
    streaming !== null && liveSources
      ? `Reading ${liveSources.length} section${liveSources.length === 1 ? '' : 's'}`
      : `Sources (${panelSources.length})`

  return (
    <section className={askCompany ? 'chat with-sources' : 'chat'}>
      <div className="chat-main">
        <div className="chat-header">
          <Link to={askCompany ? '/' : '/chats'} className="muted small back-link">
            <ArrowLeft size={14} aria-hidden="true" /> {askCompany ? 'New question' : 'All chats'}
          </Link>
          <h1>
            {conversation.document_title ??
              messages.find((m) => m.role === 'user')?.content ??
              'Ask the company'}
          </h1>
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

          {messages.map((message, index) => {
            if (message.role === 'user') {
              return (
                <div key={message.id} className="bubble user">
                  {message.content}
                </div>
              )
            }
            const isNotFound = message.content.startsWith(NOT_FOUND_PREFIX)
            const question = messages[index - 1]?.content ?? ''
            const sources = message.sources ?? []
            const available = new Set(sources.map((s) => s.number))
            const isPanelMessage = message.id === panelMessage?.id
            return (
              <div key={message.id} className="answer">
                <div className="answer-avatar" aria-hidden="true">
                  <Sparkles size={15} />
                </div>
                <div className="answer-content">
                  {isNotFound ? (
                    <div className="not-found">
                      <SearchX size={18} aria-hidden="true" />
                      <div>
                        <strong>No matching documents</strong>
                        <p>{message.content}</p>
                        <button type="button" className="secondary" onClick={() => rephrase(question)}>
                          Rephrase the question
                        </button>
                      </div>
                    </div>
                  ) : (
                    <AnswerBody
                      content={message.content}
                      available={message.sources ? available : undefined}
                      active={isPanelMessage ? selected.number : null}
                      onCite={(number) => setSelected({ messageId: message.id, number })}
                    />
                  )}
                  <AnswerActions message={message} onRate={(rating) => rate(message, rating)} />
                </div>
              </div>
            )
          })}

          {streaming !== null && (
            <div className="answer">
              <div className="answer-avatar" aria-hidden="true">
                <Sparkles size={15} />
              </div>
              <div className="answer-content" aria-live="polite" aria-busy="true">
                {askCompany && (
                  <p className="progress">
                    {liveSources === null ? (
                      <>
                        <LoaderCircle size={14} className="spin" aria-hidden="true" /> Searching
                        documents…
                      </>
                    ) : (
                      <>
                        <Check size={14} aria-hidden="true" /> Found {liveSources.length} relevant
                        section{liveSources.length === 1 ? '' : 's'}
                        {!streaming && ' · writing answer…'}
                      </>
                    )}
                  </p>
                )}
                {streaming ? (
                  <AnswerBody content={streaming} />
                ) : (
                  !askCompany && <p className="muted">Thinking…</p>
                )}
                <span className="cursor" aria-hidden="true" />
              </div>
            </div>
          )}

          {streaming === null && lastMessage?.follow_ups && lastMessage.follow_ups.length > 0 && (
            <div className="related">
              <span className="muted small">Related questions</span>
              {lastMessage.follow_ups.map((question) => (
                <button key={question} type="button" onClick={() => ask(question)}>
                  <CornerDownRight size={14} aria-hidden="true" /> {question}
                </button>
              ))}
            </div>
          )}
          <div ref={bottomRef} />
        </div>

        {error && <p className="error">{error}</p>}

        <form className="chat-input" onSubmit={handleSubmit}>
          <textarea
            ref={inputRef}
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={askCompany ? 'Ask a follow-up question…' : 'Ask a question about this document…'}
            rows={2}
            maxLength={4000}
            disabled={streaming !== null}
          />
          {streaming !== null ? (
            <button
              type="button"
              className="secondary icon-only"
              aria-label="Stop"
              onClick={() => abortRef.current?.abort()}
            >
              <Square size={16} />
            </button>
          ) : (
            <button type="submit" className="icon-only" aria-label="Send" disabled={!draft.trim()}>
              <ArrowUp size={18} />
            </button>
          )}
        </form>
      </div>

      {askCompany && (
        <SourcesPanel
          sources={panelSources}
          title={panelTitle}
          active={streaming === null ? selected.number : null}
          onSelect={(number) =>
            setSelected({ messageId: panelMessage?.id ?? null, number })
          }
          emptyText={
            streaming !== null
              ? 'Searching…'
              : 'Sources appear here. Click a number in an answer to see where it came from.'
          }
        />
      )}
    </section>
  )
}
