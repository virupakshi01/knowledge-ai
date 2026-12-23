import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { api, errorMessage } from '../api'
import { formatDate } from '../format'
import type { Conversation } from '../types'

export function ChatsPage() {
  const [conversations, setConversations] = useState<Conversation[] | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let ignore = false
    api
      .listConversations()
      .then((list) => {
        if (!ignore) setConversations(list)
      })
      .catch((err) => {
        if (!ignore) setError(errorMessage(err))
      })
    return () => {
      ignore = true
    }
  }, [])

  async function handleDelete(conversation: Conversation) {
    if (!window.confirm(`Delete the chat "${conversation.title}"?`)) return
    try {
      await api.deleteConversation(conversation.id)
      setConversations((current) => current?.filter((c) => c.id !== conversation.id) ?? null)
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  return (
    <section>
      <div className="page-header">
        <h1>Chats</h1>
      </div>
      {error && <p className="error">{error}</p>}

      {conversations === null ? (
        <p className="muted">Loading…</p>
      ) : conversations.length === 0 ? (
        <p className="empty">
          No chats yet. <Link to="/ask">Ask the company</Link> a question, or open{' '}
          <Link to="/">Documents</Link> and press <strong>Chat</strong> on a document.
        </p>
      ) : (
        <ul className="chat-list">
          {conversations.map((conversation) => (
            <li key={conversation.id}>
              <Link to={`/chats/${conversation.id}`}>
                <strong>{conversation.title}</strong>
                <span className="muted small">
                  {conversation.document_title ? 'Document chat' : 'Ask the company'} · Last active{' '}
                  {formatDate(conversation.updated_at)}
                </span>
              </Link>
              <button type="button" className="danger" onClick={() => handleDelete(conversation)}>
                Delete
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
