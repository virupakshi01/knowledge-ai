import { useEffect, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { api, errorMessage } from '../api'
import { useAuth } from '../auth/auth-context'
import type { Department, Visibility } from '../types'

export function UploadPage() {
  const { user } = useAuth()
  const navigate = useNavigate()
  const isDepartmentAdmin = user?.role === 'department_admin'

  const [departments, setDepartments] = useState<Department[]>([])
  const [file, setFile] = useState<File | null>(null)
  const [title, setTitle] = useState('')
  const [visibility, setVisibility] = useState<Visibility>('all_staff')
  // Department admins can only upload to their own department.
  const [departmentId, setDepartmentId] = useState(user?.department_id ?? '')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    api
      .listDepartments()
      .then(setDepartments)
      .catch((err) => setError(errorMessage(err)))
  }, [])

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!file) return
    setError('')
    setSubmitting(true)

    const form = new FormData()
    form.append('file', file)
    if (title.trim()) form.append('title', title.trim())
    form.append('visibility', visibility)
    if (departmentId) form.append('department_id', departmentId)

    try {
      await api.uploadDocument(form)
      navigate('/')
    } catch (err) {
      setError(errorMessage(err))
      setSubmitting(false)
    }
  }

  return (
    <section className="narrow">
      <h1>Upload document</h1>
      <form className="card" onSubmit={handleSubmit}>
        <label>
          File <span className="muted small">(PDF, TXT, MD or DOCX, up to 20 MB)</span>
          <input
            type="file"
            accept=".pdf,.txt,.md,.docx"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            required
          />
        </label>

        <label>
          Title <span className="muted small">(optional, defaults to the file name)</span>
          <input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={300} />
        </label>

        <label>
          Who can see it
          <select
            value={visibility}
            onChange={(e) => setVisibility(e.target.value as Visibility)}
          >
            <option value="all_staff">All staff</option>
            <option value="department">One department only</option>
          </select>
        </label>

        <label>
          Department
          <select
            value={departmentId}
            onChange={(e) => setDepartmentId(e.target.value)}
            disabled={isDepartmentAdmin}
            required={visibility === 'department'}
          >
            <option value="">{visibility === 'department' ? 'Choose…' : 'None'}</option>
            {departments.map((d) => (
              <option key={d.id} value={d.id}>
                {d.name}
              </option>
            ))}
          </select>
        </label>

        {error && <p className="error">{error}</p>}
        <div className="row">
          <button type="submit" disabled={submitting || !file}>
            {submitting ? 'Uploading…' : 'Upload'}
          </button>
          <button type="button" className="secondary" onClick={() => navigate('/')}>
            Cancel
          </button>
        </div>
      </form>
    </section>
  )
}
