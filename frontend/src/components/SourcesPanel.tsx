import { FileText } from 'lucide-react'
import { useEffect, useRef } from 'react'
import type { Source } from '../types'

interface Props {
  sources: Source[]
  title: string
  active: number | null // highlighted card
  onSelect: (number: number) => void
  emptyText: string
}

// The documents behind an answer: one card per source, with a short quote.
export function SourcesPanel({ sources, title, active, onSelect, emptyText }: Props) {
  const listRef = useRef<HTMLOListElement>(null)

  // Bring the highlighted card into view when a citation chip is clicked.
  useEffect(() => {
    if (active === null) return
    listRef.current
      ?.querySelector(`[data-source="${active}"]`)
      ?.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [active, sources])

  return (
    <aside className="sources-panel" aria-label="Sources">
      <h2>{title}</h2>
      {sources.length === 0 ? (
        <p className="muted small">{emptyText}</p>
      ) : (
        <ol ref={listRef}>
          {sources.map((source) => (
            <li key={source.number} data-source={source.number}>
              <button
                type="button"
                className={`source-card${source.number === active ? ' active' : ''}`}
                aria-pressed={source.number === active}
                onClick={() => onSelect(source.number)}
              >
                <span className="source-title">
                  <span className="cite">{source.number}</span>
                  <FileText size={15} aria-hidden="true" />
                  <strong>{source.document_title}</strong>
                </span>
                {source.section && <span className="source-section">{source.section}</span>}
                {source.snippet && <q className="source-quote">{source.snippet}</q>}
                <span className="source-match">{Math.round(source.similarity * 100)}% match</span>
              </button>
            </li>
          ))}
        </ol>
      )}
    </aside>
  )
}
