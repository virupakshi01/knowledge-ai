import Markdown, { type Components } from 'react-markdown'

// "[2]" in the answer, but not "[text](url)", which is already a Markdown link.
const CITATION = /\[(\d{1,2})\](?!\()/g

// Turn citations into links Markdown understands ("[2](#cite-2)"), so they can be drawn as
// clickable chips below. Raw HTML in answers is never rendered (react-markdown's default).
function linkCitations(text: string): string {
  return text.replace(CITATION, '[$1](#cite-$1)')
}

interface Props {
  content: string
  onCite?: (number: number) => void
  available?: Set<number> // source numbers that still exist; others look faded
  active?: number | null // the citation whose source card is highlighted
}

// An answer rendered as Markdown (bold, lists, tables), with citations as small round chips.
export function AnswerBody({ content, onCite, available, active }: Props) {
  const components: Components = {
    a: ({ href, children }) => {
      if (href?.startsWith('#cite-')) {
        const number = Number(href.slice('#cite-'.length))
        const missing = available !== undefined && !available.has(number)
        return (
          <button
            type="button"
            className={`cite${number === active ? ' active' : ''}${missing ? ' missing' : ''}`}
            aria-label={missing ? `Source ${number} (no longer available)` : `Show source ${number}`}
            title={missing ? 'This source is no longer available to you' : undefined}
            onClick={() => onCite?.(number)}
          >
            {number}
          </button>
        )
      }
      return (
        <a href={href} target="_blank" rel="noreferrer">
          {children}
        </a>
      )
    },
  }

  return (
    <div className="markdown">
      <Markdown components={components}>{linkCitations(content)}</Markdown>
    </div>
  )
}
