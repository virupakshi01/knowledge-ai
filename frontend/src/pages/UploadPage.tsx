import { CloudUpload, FileText, Globe, Lock, X } from 'lucide-react'
import { useEffect, useRef, useState, type DragEvent, type FormEvent } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { api, errorMessage } from '../api'
import { useAuth } from '../auth/auth-context'
import { formatBytes } from '../format'
import type { Department, Visibility } from '../types'

const ACCEPT = '.pdf,.txt,.md,.docx'
const ALLOWED = ['.pdf', '.txt', '.md', '.docx']

function allowed(file: File): boolean {
  return ALLOWED.some((ext) => file.name.toLowerCase().endsWith(ext))
}

export function UploadPage() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const isDepartmentAdmin = user?.role === 'department_admin'
  const inputRef = useRef<HTMLInputElement>(null)

  const [departments, setDepartments] = useState<Department[]>([])
  // A file dropped on the Documents page arrives in the navigation state.
  const [file, setFile] = useState<File | null>(
    () => (location.state as { file?: File } | null)?.file ?? null,
  )
  const [title, setTitle] = useState('')
  const [visibility, setVisibility] = useState<Visibility>(
    isDepartmentAdmin ? 'department' : 'all_staff',
  )
  // Department admins can only upload to their own department.
  const [departmentId, setDepartmentId] = useState(user?.department_id ?? '')
  const [dragging, setDragging] = useState(false)
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    api
      .listDepartments()
      .then(setDepartments)
      .catch((err) => setError(errorMessage(err)))
  }, [])

  function choose(chosen: File | undefined) {
    if (!chosen) return
    if (!allowed(chosen)) {
      setError('Choose a PDF, Word (.docx), Markdown (.md) or text (.txt) file.')
      return
    }
    setError('')
    setFile(chosen)
  }

  function handleDrop(event: DragEvent) {
    event.preventDefault()
    setDragging(false)
    choose(event.dataTransfer.files[0])
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!file) {
      setError('Choose a file first.')
      return
    }
    if (visibility === 'department' && !departmentId) {
      setError('Choose which department can see it.')
      return
    }
    setError('')
    setSubmitting(true)

    const form = new FormData()
    form.append('file', file)
    if (title.trim()) form.append('title', title.trim())
    form.append('visibility', visibility)
    if (departmentId) form.append('department_id', departmentId)

    try {
      const doc = await api.uploadDocument(form)
      navigate(`/documents?open=${doc.id}`)
    } catch (err) {
      setError(errorMessage(err))
      setSubmitting(false)
    }
  }

  return (
    <section className="narrow">
      <div className="page-header">
        <div>
          <h1>Upload a document</h1>
          <p className="muted small">It's summarized and indexed for search automatically.</p>
        </div>
      </div>

      <form className="card form" onSubmit={handleSubmit} noValidate>
        {file ? (
          <div className="file-chosen">
            <FileText size={22} aria-hidden="true" />
            <span>
              <strong>{file.name}</strong>
              <span className="muted small">{formatBytes(file.size)}</span>
            </span>
            <button
              type="button"
              className="ghost icon-only"
              aria-label="Remove file"
              onClick={() => setFile(null)}
            >
              <X size={18} />
            </button>
          </div>
        ) : (
          <button
            type="button"
            className={`dropzone${dragging ? ' active' : ''}`}
            onClick={() => inputRef.current?.click()}
            onDragOver={(e) => {
              e.preventDefault()
              setDragging(true)
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={handleDrop}
          >
            <CloudUpload size={32} aria-hidden="true" />
            <strong>Drop a file here, or click to choose</strong>
            <span className="muted small">PDF, Word, Markdown or text · up to 20 MB</span>
          </button>
        )}
        <input
          ref={inputRef}
          type="file"
          accept={ACCEPT}
          hidden
          onChange={(e) => {
            choose(e.target.files?.[0])
            e.target.value = ''
          }}
        />

        <label>
          Title <span className="muted small">(optional, defaults to the file name)</span>
          <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={300} />
        </label>

        <fieldset className="choice-group">
          <legend>Who can see it</legend>
          <label className={`choice${visibility === 'all_staff' ? ' selected' : ''}`}>
            <input
              type="radio"
              name="visibility"
              value="all_staff"
              checked={visibility === 'all_staff'}
              onChange={() => setVisibility('all_staff')}
              disabled={isDepartmentAdmin}
            />
            <Globe size={18} aria-hidden="true" />
            <span>
              <strong>All staff</strong>
              <span className="muted small">Everyone in the company</span>
            </span>
          </label>
          <label className={`choice${visibility === 'department' ? ' selected' : ''}`}>
            <input
              type="radio"
              name="visibility"
              value="department"
              checked={visibility === 'department'}
              onChange={() => setVisibility('department')}
            />
            <Lock size={18} aria-hidden="true" />
            <span>
              <strong>One department</strong>
              <span className="muted small">Only its members (and org admins)</span>
            </span>
          </label>
        </fieldset>

        <label>
          Department
          <select
            value={departmentId}
            onChange={(e) => setDepartmentId(e.target.value)}
            disabled={isDepartmentAdmin}
          >
            <option value="">{visibility === 'department' ? 'Choose…' : 'None'}</option>
            {departments.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>
        </label>

        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div className="row">
          <button type="submit" disabled={submitting}>
            {submitting ? 'Uploading…' : 'Upload'}
          </button>
          <button type="button" className="secondary" onClick={() => navigate('/documents')}>
            Cancel
          </button>
        </div>
      </form>
    </section>
  )
}
