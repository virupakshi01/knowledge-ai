import { CircleCheck, SearchX, ThumbsDown, TriangleAlert } from 'lucide-react'
import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { api, errorMessage } from '../api'
import { formatDate } from '../format'
import type { Insights } from '../types'

const PERIODS = [7, 30, 90]

const FEATURE_LABELS: Record<string, string> = {
  ask: 'Ask the company',
  ask_search: 'Question search',
  chat: 'Document chat',
  document_insights: 'Summaries',
  document_indexing: 'Indexing',
}

const percent = (value: number | null) => (value === null ? '—' : `${Math.round(value * 100)}%`)
const dollars = (value: string | number) =>
  Number(value).toLocaleString(undefined, { style: 'currency', currency: 'USD' })

// For org admins: how the assistant is used, where it falls short, and what it costs.
export function InsightsPage() {
  const [days, setDays] = useState(30)
  const [data, setData] = useState<Insights | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    let ignore = false
    api
      .getInsights(days)
      .then((result) => {
        if (!ignore) setData(result)
      })
      .catch((err) => {
        if (!ignore) setError(errorMessage(err))
      })
    return () => {
      ignore = true
    }
  }, [days])

  const maxCost = Math.max(0.000001, ...(data?.cost_by_feature.map((c) => Number(c.cost_usd)) ?? []))

  return (
    <section>
      <div className="page-header">
        <div>
          <h1>Insights</h1>
          <p className="muted small">Questions are shown without who asked them.</p>
        </div>
        <select
          value={days}
          onChange={(e) => {
            setData(null)
            setDays(Number(e.target.value))
          }}
          aria-label="Period"
        >
          {PERIODS.map((p) => (
            <option key={p} value={p}>
              Last {p} days
            </option>
          ))}
        </select>
      </div>
      {error && <p className="error">{error}</p>}

      {data === null ? (
        !error && <div className="metrics" aria-busy="true">{[1, 2, 3, 4].map((n) => <div key={n} className="metric skeleton" />)}</div>
      ) : (
        <>
          <div className="metrics">
            <div className="metric">
              <span>Questions</span>
              <strong>{data.questions.toLocaleString()}</strong>
            </div>
            <div className="metric">
              <span>Answered from documents</span>
              <strong>{percent(data.answered_rate)}</strong>
            </div>
            <div className="metric">
              <span>Rated helpful</span>
              <strong>{percent(data.helpful_rate)}</strong>
              <small className="muted">
                {data.feedback_up} up · {data.feedback_down} down
              </small>
            </div>
            <div className="metric">
              <span>AI cost</span>
              <strong>{dollars(data.ai_cost_usd)}</strong>
            </div>
          </div>

          <div className="panels">
            <div className="panel">
              <h2>
                <SearchX size={17} aria-hidden="true" className="warning-text" /> Couldn't answer
              </h2>
              {data.unanswered.length === 0 ? (
                <p className="muted small">Every question found an answer.</p>
              ) : (
                <ul className="rows">
                  {data.unanswered.map((q) => (
                    <li key={q.question}>
                      <span>{q.question}</span>
                      <span className="muted small">{q.count}×</span>
                    </li>
                  ))}
                </ul>
              )}
              <p className="panel-hint">Probably missing documents. Consider uploading them.</p>
            </div>

            <div className="panel">
              <h2>
                <ThumbsDown size={17} aria-hidden="true" className="danger-text" /> Marked unhelpful
              </h2>
              {data.disliked.length === 0 ? (
                <p className="muted small">No thumbs-down yet.</p>
              ) : (
                <ul className="rows">
                  {data.disliked.map((d) => (
                    <li key={`${d.rated_at}-${d.question}`} title={d.answer}>
                      <span>{d.question || '(question removed)'}</span>
                      <span className="muted small">{formatDate(d.rated_at)}</span>
                    </li>
                  ))}
                </ul>
              )}
              <p className="panel-hint">Check whether these documents are wrong or out of date.</p>
            </div>
          </div>

          <div className="panels">
            <div className="panel">
              <h2>Documents</h2>
              <div className="health">
                <Link to="/documents?status=searchable" className="chip success">
                  <CircleCheck size={13} aria-hidden="true" /> {data.documents.searchable} searchable
                </Link>
                <Link to="/documents?status=processing" className="chip info">
                  {data.documents.processing} processing
                </Link>
                <Link to="/documents?status=failed" className="chip danger">
                  <TriangleAlert size={13} aria-hidden="true" /> {data.documents.failed} failed
                </Link>
                <Link to="/documents?status=not_indexed" className="chip">
                  {data.documents.not_indexed} not indexed
                </Link>
              </div>
              <p className="panel-hint">
                {data.documents.total} document{data.documents.total === 1 ? '' : 's'} in total.
              </p>
            </div>

            <div className="panel">
              <h2>Cost by feature</h2>
              {data.cost_by_feature.length === 0 ? (
                <p className="muted small">No AI calls in this period.</p>
              ) : (
                <div className="bars">
                  {data.cost_by_feature.map((c) => (
                    <div key={c.feature} className="bar-row">
                      <span>{FEATURE_LABELS[c.feature] ?? c.feature}</span>
                      <span className="bar-track">
                        <span
                          className="bar"
                          style={{ width: `${Math.max(2, (Number(c.cost_usd) / maxCost) * 100)}%` }}
                        />
                      </span>
                      <span className="bar-value">{dollars(c.cost_usd)}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </>
      )}
    </section>
  )
}
