import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { api, errorMessage } from '../api'
import { isAdmin, useAuth } from '../auth/auth-context'
import { formatBytes, formatDate } from '../format'
import type { Department, DocumentItem, User } from '../types'

// Same rule as can_manage() in the backend. The backend still enforces it.
function canManage(user: User | null, doc: DocumentItem): boolean {
  if (user?.role === 'org_admin') return true
  return user?.role === 'department_admin' && doc.department_id === user.department_id
}

// Is the AI summary still on its way? Time limits stop endless polling if AI is turned off
// (status stays "uploaded") or the server restarted mid-job (stuck on "processing").
function isPending(doc: DocumentItem): boolean {
  const ageMs = Date.now() - Date.parse(doc.updated_at)
  if (doc.status === 'processing') return ageMs < 10 * 60_000
  return doc.status === 'uploaded' && ageMs < 60_000
}

const POLL_INTERVAL_MS = 3000

// Whether "Ask the company" search can find this document yet.
function SearchStatus({ doc }: { doc: DocumentItem }) {
  if (doc.status !== 'ready') return null
  return doc.chunk_count > 0 ? (
    <div className="search-status ok" title="Indexed for Ask the company">
      Searchable · {doc.chunk_count} section{doc.chunk_count === 1 ? '' : 's'}
    </div>
  ) : (
    <div className="search-status muted" title="Use Re-index all to make it searchable">
      Not indexed for search
    </div>
  )
}

// Summary, tags, or why there is none.
function DocumentInsights({ doc }: { doc: DocumentItem }) {
  if (doc.status === 'failed') {
    return <p className="doc-error small">Summary failed: {doc.processing_error}</p>
  }
  if (isPending(doc)) {
    return <span className="badge pending">Summarizing…</span>
  }
  if (!doc.summary) return null
  return (
    <>
      <p className="doc-summary">{doc.summary}</p>
      {doc.tags && doc.tags.length > 0 && (
        <div className="tags">
          {doc.tags.map((tag) => (
            <span key={tag} className="tag">
              {tag}
            </span>
          ))}
        </div>
      )}
    </>
  )
}

export function DocumentsPage() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const [documents, setDocuments] = useState<DocumentItem[] | null>(null)
  const [departments, setDepartments] = useState<Department[]>([])
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  // Load documents and departments once when the page opens.
  useEffect(() => {
    let ignore = false // set when the page closes, so a late response doesn't update it
    Promise.all([api.listDocuments(), api.listDepartments()])
      .then(([docs, depts]) => {
        if (ignore) return
        setDocuments(docs)
        setDepartments(depts)
      })
      .catch((err) => {
        if (!ignore) setError(errorMessage(err))
      })
    return () => {
      ignore = true
    }
  }, [])

  // While any summary is being generated, refresh the list every few seconds.
  const hasPending = documents?.some(isPending) ?? false
  useEffect(() => {
    if (!hasPending) return
    const timer = window.setInterval(() => {
      api
        .listDocuments()
        .then(setDocuments)
        .catch(() => {}) // keep showing the current list if one refresh fails
    }, POLL_INTERVAL_MS)
    return () => window.clearInterval(timer)
  }, [hasPending])

  function departmentName(id: string | null): string {
    return departments.find((d) => d.id === id)?.name ?? 'Unknown'
  }

  async function handleDownload(doc: DocumentItem) {
    try {
      await api.downloadDocument(doc)
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  async function handleReindexAll() {
    const message =
      'Re-summarize and re-index every document for search? This calls the AI for each one.'
    if (!window.confirm(message)) return
    try {
      const { scheduled } = await api.reindexAll()
      setNotice(`Re-indexing ${scheduled} document${scheduled === 1 ? '' : 's'}…`)
      // Show them as in progress right away; polling picks up the results.
      const now = new Date().toISOString()
      setDocuments(
        (current) =>
          current?.map((d) => ({ ...d, status: 'processing', updated_at: now }) as DocumentItem) ??
          null,
      )
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  async function handleChat(doc: DocumentItem) {
    try {
      const conversation = await api.createConversation(doc.id)
      navigate(`/chats/${conversation.id}`)
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  async function handleRetry(doc: DocumentItem) {
    try {
      await api.reprocessDocument(doc.id)
      // Show it as in progress right away; polling picks up the result.
      const retrying: DocumentItem = {
        ...doc,
        status: 'processing',
        processing_error: null,
        updated_at: new Date().toISOString(),
      }
      setDocuments((current) => current?.map((d) => (d.id === doc.id ? retrying : d)) ?? null)
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  async function handleDelete(doc: DocumentItem) {
    if (!window.confirm(`Delete "${doc.title}"? This can't be undone.`)) return
    try {
      await api.deleteDocument(doc.id)
      setDocuments((current) => current?.filter((d) => d.id !== doc.id) ?? null)
    } catch (err) {
      setError(errorMessage(err))
    }
  }

  return (
    <section>
      <div className="page-header">
        <h1>Documents</h1>
        <div className="row">
          {user?.role === 'org_admin' && (
            <button type="button" className="secondary" onClick={handleReindexAll}>
              Re-index all
            </button>
          )}
          {isAdmin(user) && (
            <Link className="button" to="/upload">
              Upload document
            </Link>
          )}
        </div>
      </div>

      {notice && <p className="notice">{notice}</p>}
      {error && <p className="error">{error}</p>}

      {documents === null ? (
        <p className="muted">Loading…</p>
      ) : documents.length === 0 ? (
        <p className="empty">No documents yet.</p>
      ) : (
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Title</th>
                <th>Visible to</th>
                <th>Details</th>
                <th aria-label="Actions" />
              </tr>
            </thead>
            <tbody>
              {documents.map((doc) => (
                <tr key={doc.id}>
                  <td className="doc-cell">
                    <strong>{doc.title}</strong>
                    <div className="muted small">{doc.filename}</div>
                    <DocumentInsights doc={doc} />
                  </td>
                  <td>
                    {doc.visibility === 'all_staff' ? (
                      <span className="badge">All staff</span>
                    ) : (
                      <span className="badge dept">{departmentName(doc.department_id)} only</span>
                    )}
                  </td>
                  <td className="small">
                    v{doc.version} · {formatBytes(doc.size_bytes)}
                    <div className="muted">{formatDate(doc.updated_at)}</div>
                    <SearchStatus doc={doc} />
                  </td>
                  <td className="actions">
                    {doc.status === 'ready' && (
                      <button type="button" onClick={() => handleChat(doc)}>
                        Chat
                      </button>
                    )}
                    <button type="button" className="secondary" onClick={() => handleDownload(doc)}>
                      Download
                    </button>
                    {canManage(user, doc) && doc.status === 'failed' && (
                      <button type="button" className="secondary" onClick={() => handleRetry(doc)}>
                        Retry
                      </button>
                    )}
                    {canManage(user, doc) && (
                      <button type="button" className="danger" onClick={() => handleDelete(doc)}>
                        Delete
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
