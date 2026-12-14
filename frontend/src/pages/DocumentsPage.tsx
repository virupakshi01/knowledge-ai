import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { api, errorMessage } from '../api'
import { isAdmin, useAuth } from '../auth/auth-context'
import { formatBytes, formatDate } from '../format'
import type { Department, DocumentItem, User } from '../types'

// Same rule as can_manage() in the backend. The backend still enforces it.
function canManage(user: User | null, doc: DocumentItem): boolean {
  if (user?.role === 'org_admin') return true
  return user?.role === 'department_admin' && doc.department_id === user.department_id
}

export function DocumentsPage() {
  const { user } = useAuth()
  const [documents, setDocuments] = useState<DocumentItem[] | null>(null)
  const [departments, setDepartments] = useState<Department[]>([])
  const [error, setError] = useState('')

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
        {isAdmin(user) && (
          <Link className="button" to="/upload">
            Upload document
          </Link>
        )}
      </div>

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
                <th>Version</th>
                <th>Size</th>
                <th>Updated</th>
                <th aria-label="Actions" />
              </tr>
            </thead>
            <tbody>
              {documents.map((doc) => (
                <tr key={doc.id}>
                  <td>
                    <strong>{doc.title}</strong>
                    <div className="muted small">{doc.filename}</div>
                  </td>
                  <td>
                    {doc.visibility === 'all_staff' ? (
                      <span className="badge">All staff</span>
                    ) : (
                      <span className="badge dept">{departmentName(doc.department_id)} only</span>
                    )}
                  </td>
                  <td>v{doc.version}</td>
                  <td>{formatBytes(doc.size_bytes)}</td>
                  <td>{formatDate(doc.updated_at)}</td>
                  <td className="actions">
                    <button type="button" className="secondary" onClick={() => handleDownload(doc)}>
                      Download
                    </button>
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
