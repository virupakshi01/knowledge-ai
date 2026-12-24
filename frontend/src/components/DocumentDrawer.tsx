import { Download, FileUp, MessageSquare, RotateCw, Trash2, TriangleAlert, X } from 'lucide-react'
import { useEffect, useRef } from 'react'
import { formatBytes, formatDate } from '../format'
import type { DocumentItem } from '../types'
import { FileIcon, StatusChip } from './DocumentBits'

interface Props {
  doc: DocumentItem
  departmentName: string | null
  manage: boolean // the user may change or delete it
  busy: boolean
  onClose: () => void
  onChat: () => void
  onDownload: () => void
  onRetry: () => void
  onReplace: (file: File) => void
  onDelete: () => void
}

// A panel that slides in from the right with everything about one document.
export function DocumentDrawer(props: Props) {
  const { doc, departmentName, manage, busy, onClose } = props
  const fileRef = useRef<HTMLInputElement>(null)
  const closeRef = useRef<HTMLButtonElement>(null)

  // Esc closes; focus starts on the close button so keyboard users land inside the panel.
  useEffect(() => {
    closeRef.current?.focus()
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [onClose])

  return (
    <>
      <div className="backdrop" onClick={onClose} aria-hidden="true" />
      <aside className="drawer" role="dialog" aria-modal="true" aria-labelledby="drawer-title">
        <div className="drawer-header">
          <FileIcon doc={doc} size={22} />
          <div className="drawer-heading">
            <h2 id="drawer-title">{doc.title}</h2>
            <span className="muted small">{doc.filename}</span>
          </div>
          <button ref={closeRef} type="button" className="ghost icon-only" aria-label="Close" onClick={onClose}>
            <X size={18} />
          </button>
        </div>

        <div className="drawer-body">
          <StatusChip doc={doc} />

          {doc.status === 'failed' && (
            <div className="alert danger">
              <TriangleAlert size={16} aria-hidden="true" />
              <span>{doc.processing_error ?? 'Processing failed.'}</span>
            </div>
          )}

          {doc.summary && (
            <section>
              <h3>Summary</h3>
              <p className="drawer-summary">{doc.summary}</p>
            </section>
          )}

          {doc.tags && doc.tags.length > 0 && (
            <div className="tags">
              {doc.tags.map((tag) => (
                <span key={tag} className="tag">
                  {tag}
                </span>
              ))}
            </div>
          )}

          <section>
            <h3>Details</h3>
            <dl className="details">
              <dt>Visible to</dt>
              <dd>{doc.visibility === 'all_staff' ? 'All staff' : `${departmentName ?? 'One department'} only`}</dd>
              <dt>Version</dt>
              <dd>v{doc.version}</dd>
              <dt>Size</dt>
              <dd>{formatBytes(doc.size_bytes)}</dd>
              <dt>Search sections</dt>
              <dd>{doc.chunk_count}</dd>
              <dt>Uploaded</dt>
              <dd>{formatDate(doc.created_at)}</dd>
              <dt>Last updated</dt>
              <dd>{formatDate(doc.updated_at)}</dd>
            </dl>
          </section>
        </div>

        <div className="drawer-actions">
          {doc.status === 'ready' && (
            <button type="button" onClick={props.onChat} disabled={busy}>
              <MessageSquare size={16} aria-hidden="true" /> Ask about this document
            </button>
          )}
          <button type="button" className="secondary" onClick={props.onDownload}>
            <Download size={16} aria-hidden="true" /> Download
          </button>
          {manage && (
            <>
              {doc.status === 'failed' && (
                <button type="button" className="secondary" onClick={props.onRetry} disabled={busy}>
                  <RotateCw size={16} aria-hidden="true" /> Retry
                </button>
              )}
              <button type="button" className="secondary" onClick={() => fileRef.current?.click()} disabled={busy}>
                <FileUp size={16} aria-hidden="true" /> Upload new version
              </button>
              <input
                ref={fileRef}
                type="file"
                accept=".pdf,.txt,.md,.docx"
                hidden
                onChange={(e) => {
                  const file = e.target.files?.[0]
                  e.target.value = '' // choosing the same file again still triggers onChange
                  if (file) props.onReplace(file)
                }}
              />
              <button type="button" className="danger" onClick={props.onDelete} disabled={busy}>
                <Trash2 size={16} aria-hidden="true" /> Delete
              </button>
            </>
          )}
        </div>
      </aside>
    </>
  )
}
