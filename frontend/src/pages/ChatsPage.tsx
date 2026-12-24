import { FileText, MessagesSquare, Search, Trash2 } from 'lucide-react'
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
      window.dispatchEvent(new Event('conversations-changed')) // update the sidebar too
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  return (
    <section className="narrow-wide">
      <div className="page-header">
        <h1>Chats</h1>
        <Link className="button" to="/">
          <Search size={16} aria-hidden="true" /> New question
        </Link>
      </div>
      {error && <p className="error">{error}</p>}

      {conversations === null ? (
        <div className="list-card" aria-busy="true">
          {[1, 2, 3].map((n) => (
            <div key={n} className="list-row skeleton-row" />
          ))}
        </div>
      ) : conversations.length === 0 ? (
        <div className="empty-state">
          <MessagesSquare size={36} aria-hidden="true" />
          <h2>No chats yet</h2>
          <p className="muted">
            Ask the company a question, or open a document and choose “Ask about this document”.
          </p>
          <Link className="button" to="/">
            Ask a question
          </Link>
        </div>
      ) : (
        <ul className="list-card">
          {conversations.map((conversation) => {
            const Icon = conversation.document_id ? FileText : Search
            return (
              <li key={conversation.id} className="list-row">
                <Link to={`/chats/${conversation.id}`} className="list-row-main">
                  <span className="list-icon" aria-hidden="true">
                    <Icon size={16} />
                  </span>
                  <span className="list-text">
                    <strong>{conversation.title}</strong>
                    <span className="muted small">
                      {conversation.document_title
                        ? `About ${conversation.document_title}`
                        : 'Ask the company'}{' '}
                      · {formatDate(conversation.updated_at)}
                    </span>
                  </span>
                </Link>
                <button
                  type="button"
                  className="ghost icon-only"
                  aria-label={`Delete "${conversation.title}"`}
                  onClick={() => handleDelete(conversation)}
                >
                  <Trash2 size={16} />
                </button>
              </li>
            )
          })}
        </ul>
      )}
    </section>
  )
}
