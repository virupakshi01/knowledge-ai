import type { DocumentItem, User } from './types'

// Server times are UTC. Postgres sends "+00:00"; a time without a zone is read as UTC too,
// not as local time (which would make a new upload look hours old).
export function parseServerDate(iso: string): number {
  return Date.parse(/[zZ]|[+-]\d\d:?\d\d$/.test(iso) ? iso : `${iso}Z`)
}

// Same rule as can_manage() in the backend. The backend still enforces it.
export function canManage(user: User | null, doc: DocumentItem): boolean {
  if (user?.role === 'org_admin') return true
  return user?.role === 'department_admin' && doc.department_id === user.department_id
}

// Is the AI summary still on its way? Time limits stop endless polling if AI is turned off
// (status stays "uploaded") or the server restarted mid-job (stuck on "processing").
export function isPending(doc: DocumentItem): boolean {
  const ageMs = Date.now() - parseServerDate(doc.updated_at)
  if (doc.status === 'processing') return ageMs < 10 * 60_000
  return doc.status === 'uploaded' && ageMs < 60_000
}

export type SearchState = 'searchable' | 'processing' | 'failed' | 'not_indexed'

export function searchState(doc: DocumentItem): SearchState {
  if (doc.status === 'failed') return 'failed'
  if (isPending(doc)) return 'processing'
  return doc.status === 'ready' && doc.chunk_count > 0 ? 'searchable' : 'not_indexed'
}
