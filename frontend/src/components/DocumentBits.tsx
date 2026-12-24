import { CircleAlert, CircleCheck, FileText, FileType, LoaderCircle, Search } from 'lucide-react'
import { searchState } from '../documents'
import type { DocumentItem } from '../types'

// Green "Searchable", blue "Indexing…", red "Failed", grey "Not indexed".
export function StatusChip({ doc }: { doc: DocumentItem }) {
  const state = searchState(doc)
  if (state === 'searchable') {
    return (
      <span className="chip success" title="Found by Ask the company">
        <CircleCheck size={13} aria-hidden="true" /> Searchable · {doc.chunk_count} section
        {doc.chunk_count === 1 ? '' : 's'}
      </span>
    )
  }
  if (state === 'processing') {
    return (
      <span className="chip info">
        <LoaderCircle size={13} className="spin" aria-hidden="true" /> Summarizing and indexing…
      </span>
    )
  }
  if (state === 'failed') {
    return (
      <span className="chip danger">
        <CircleAlert size={13} aria-hidden="true" /> Failed
      </span>
    )
  }
  return (
    <span className="chip" title="An org admin can use Re-index all">
      <Search size={13} aria-hidden="true" /> Not indexed for search
    </span>
  )
}

// A small coloured file icon by type.
export function FileIcon({ doc, size = 18 }: { doc: DocumentItem; size?: number }) {
  const kind = doc.content_type.includes('pdf')
    ? 'pdf'
    : doc.content_type.includes('word')
      ? 'word'
      : 'text'
  const Icon = kind === 'text' ? FileText : FileType
  return <Icon size={size} className={`file-icon ${kind}`} aria-hidden="true" />
}
