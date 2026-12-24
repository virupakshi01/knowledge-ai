import { CloudUpload, FolderOpen, Globe, Lock, RefreshCw, Search, Upload } from 'lucide-react'
import { useCallback, useEffect, useState, type DragEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import { api, errorMessage } from '../api'
import { isAdmin, useAuth } from '../auth/auth-context'
import { FileIcon, StatusChip } from '../components/DocumentBits'
import { canManage, isPending, searchState, type SearchState } from '../documents'
import { DocumentDrawer } from '../components/DocumentDrawer'
import { formatBytes, formatDate } from '../format'
import type { Department, DocumentItem } from '../types'

const POLL_INTERVAL_MS = 3000

const STATUS_FILTERS: { value: '' | SearchState; label: string }[] = [
  { value: '', label: 'Any status' },
  { value: 'searchable', label: 'Searchable' },
  { value: 'processing', label: 'Processing' },
  { value: 'failed', label: 'Failed' },
  { value: 'not_indexed', label: 'Not indexed' },
]

const markProcessing = (doc: DocumentItem): DocumentItem => ({
  ...doc,
  status: 'processing',
  processing_error: null,
  updated_at: new Date().toISOString(),
})

export function DocumentsPage() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const [documents, setDocuments] = useState<DocumentItem[] | null>(null)
  const [departments, setDepartments] = useState<Department[]>([])
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [dragging, setDragging] = useState(false)

  // Filters live in the URL (?q=…&dept=…&status=…&open=…), so links and Back keep them.
  const query = params.get('q') ?? ''
  const deptFilter = params.get('dept') ?? ''
  const statusFilter = (params.get('status') ?? '') as '' | SearchState
  const openId = params.get('open')

  const setParam = useCallback(
    (name: string, value: string) => {
      setParams(
        (current) => {
          const next = new URLSearchParams(current)
          if (value) next.set(name, value)
          else next.delete(name)
          return next
        },
        { replace: name !== 'open' }, // opening a document is a step Back undoes
      )
    },
    [setParams],
  )
  const closeDrawer = useCallback(() => setParam('open', ''), [setParam])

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

  const departmentName = (id: string | null) => departments.find((d) => d.id === id)?.name ?? null
  const replaceInList = (doc: DocumentItem) =>
    setDocuments((current) => current?.map((d) => (d.id === doc.id ? doc : d)) ?? null)

  // One wrapper for actions: a busy state and any error.
  async function run(action: () => Promise<void>) {
    setBusy(true)
    setError('')
    try {
      await action()
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  async function handleReindexAll() {
    const message =
      'Re-summarize and re-index every document for search? This calls the AI for each one.'
    if (!window.confirm(message)) return
    await run(async () => {
      const { scheduled } = await api.reindexAll()
      setNotice(`Re-indexing ${scheduled} document${scheduled === 1 ? '' : 's'}…`)
      setDocuments((current) => current?.map(markProcessing) ?? null)
    })
  }

  // Drop a file anywhere on the page (admins): continue on the upload page with it.
  function handleDrop(event: DragEvent) {
    event.preventDefault()
    setDragging(false)
    const file = event.dataTransfer.files[0]
    if (file && isAdmin(user)) navigate('/upload', { state: { file } })
  }

  const filtered = (documents ?? []).filter((doc) => {
    const text = `${doc.title} ${doc.filename} ${(doc.tags ?? []).join(' ')}`.toLowerCase()
    if (query && !text.includes(query.toLowerCase())) return false
    if (deptFilter === 'all_staff' && doc.visibility !== 'all_staff') return false
    if (deptFilter && deptFilter !== 'all_staff' && doc.department_id !== deptFilter) return false
    return !statusFilter || searchState(doc) === statusFilter
  })
  const openDoc = documents?.find((d) => d.id === openId) ?? null

  return (
    <section
      className="documents"
      onDragOver={(e) => {
        if (!isAdmin(user)) return
        e.preventDefault()
        setDragging(true)
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragging(false)
      }}
      onDrop={handleDrop}
    >
      <div className="page-header">
        <div>
          <h1>Documents</h1>
          {documents && (
            <p className="muted small">
              {documents.length} document{documents.length === 1 ? '' : 's'} you can see
            </p>
          )}
        </div>
        <div className="row">
          {user?.role === 'org_admin' && (
            <button type="button" className="secondary" onClick={handleReindexAll} disabled={busy}>
              <RefreshCw size={16} aria-hidden="true" /> Re-index all
            </button>
          )}
          {isAdmin(user) && (
            <Link className="button" to="/upload">
              <Upload size={16} aria-hidden="true" /> Upload
            </Link>
          )}
        </div>
      </div>

      <div className="toolbar">
        <label className="search-field">
          <Search size={16} aria-hidden="true" />
          <input
            value={query}
            onChange={(e) => setParam('q', e.target.value)}
            placeholder="Filter by title, file or tag"
            aria-label="Filter documents"
          />
        </label>
        <select
          value={deptFilter}
          onChange={(e) => setParam('dept', e.target.value)}
          aria-label="Who can see it"
        >
          <option value="">Everyone and departments</option>
          <option value="all_staff">All staff only</option>
          {departments.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </select>
        <select
          value={statusFilter}
          onChange={(e) => setParam('status', e.target.value)}
          aria-label="Status"
        >
          {STATUS_FILTERS.map((f) => (
            <option key={f.value} value={f.value}>
              {f.label}
            </option>
          ))}
        </select>
      </div>

      {notice && <p className="notice">{notice}</p>}
      {error && <p className="error">{error}</p>}

      {documents === null ? (
        <div className="doc-grid" aria-busy="true" aria-label="Loading documents">
          {[1, 2, 3].map((n) => (
            <div key={n} className="doc-card skeleton" />
          ))}
        </div>
      ) : documents.length === 0 ? (
        <div className="empty-state">
          <FolderOpen size={36} aria-hidden="true" />
          <h2>No documents yet</h2>
          <p className="muted">
            {isAdmin(user)
              ? 'Upload policies, handbooks and guides, and everyone can ask questions about them.'
              : 'An admin hasn’t shared any documents with you yet.'}
          </p>
          {isAdmin(user) && (
            <Link className="button" to="/upload">
              <Upload size={16} aria-hidden="true" /> Upload the first document
            </Link>
          )}
        </div>
      ) : filtered.length === 0 ? (
        <div className="empty-state">
          <Search size={32} aria-hidden="true" />
          <h2>No matching documents</h2>
          <button type="button" className="secondary" onClick={() => setParams({})}>
            Clear filters
          </button>
        </div>
      ) : (
        <div className="doc-grid">
          {filtered.map((doc) => (
            <article key={doc.id} className="doc-card">
              <button
                type="button"
                className="doc-card-main"
                onClick={() => setParam('open', doc.id)}
              >
                <span className="doc-card-title">
                  <FileIcon doc={doc} />
                  <strong>{doc.title}</strong>
                </span>
                <span className="doc-card-meta">
                  {doc.visibility === 'all_staff' ? (
                    <Globe size={13} aria-hidden="true" />
                  ) : (
                    <Lock size={13} aria-hidden="true" />
                  )}
                  {doc.visibility === 'all_staff'
                    ? 'All staff'
                    : (departmentName(doc.department_id) ?? 'Department')}
                  {` · v${doc.version} · ${formatBytes(doc.size_bytes)}`}
                </span>
                {doc.status === 'failed' ? (
                  <span className="doc-card-error">
                    {doc.processing_error ?? 'Processing failed.'}
                  </span>
                ) : (
                  doc.summary && <span className="doc-card-summary">{doc.summary}</span>
                )}
                {doc.tags && doc.tags.length > 0 && (
                  <span className="tags">
                    {doc.tags.slice(0, 3).map((tag) => (
                      <span key={tag} className="tag">
                        {tag}
                      </span>
                    ))}
                  </span>
                )}
              </button>
              <div className="doc-card-footer">
                <StatusChip doc={doc} />
                <span className="muted small">{formatDate(doc.updated_at)}</span>
              </div>
            </article>
          ))}
        </div>
      )}

      {dragging && (
        <div className="drop-overlay">
          <CloudUpload size={40} aria-hidden="true" />
          <strong>Drop to upload</strong>
          <span>PDF, Word, Markdown or text</span>
        </div>
      )}

      {openDoc && (
        <DocumentDrawer
          doc={openDoc}
          departmentName={departmentName(openDoc.department_id)}
          manage={canManage(user, openDoc)}
          busy={busy}
          onClose={closeDrawer}
          onChat={() =>
            run(async () => {
              const conversation = await api.createConversation(openDoc.id)
              navigate(`/chats/${conversation.id}`)
            })
          }
          onDownload={() => run(() => api.downloadDocument(openDoc))}
          onRetry={() =>
            run(async () => {
              await api.reprocessDocument(openDoc.id)
              replaceInList(markProcessing(openDoc))
            })
          }
          onReplace={(file) =>
            run(async () => {
              const updated = await api.replaceFile(openDoc.id, file)
              replaceInList(markProcessing(updated))
              setNotice(`Uploaded version ${updated.version} of "${updated.title}". Re-indexing…`)
            })
          }
          onDelete={() => {
            if (!window.confirm(`Delete "${openDoc.title}"? This can't be undone.`)) return
            void run(async () => {
              await api.deleteDocument(openDoc.id)
              setDocuments((current) => current?.filter((d) => d.id !== openDoc.id) ?? null)
              closeDrawer()
            })
          }}
        />
      )}
    </section>
  )
}
