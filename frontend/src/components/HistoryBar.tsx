import type { Highlight } from '../api/client'

type Question = { id: number; question: string; page: number }

interface Props {
  questions: Question[]
  explained: number[]
  highlights: Highlight[]
  onQuestion: (q: Question) => void
  onExplanation: (page: number) => void
  onHighlight: (h: Highlight) => void
}

export default function HistoryBar({ questions, explained, highlights, onQuestion, onExplanation, onHighlight }: Props) {
  return (
    <nav className="history" aria-label="History">
      <details open>
        <summary>Questions ({questions.length})</summary>
        {[...questions].reverse().map((q) => (
          <button key={q.id} onClick={() => onQuestion(q)}>{q.question}<span className="meta">Page {q.page || '?'}</span></button>
        ))}
      </details>
      <details>
        <summary>Explanations ({explained.length})</summary>
        {explained.map((p) => <button key={p} onClick={() => onExplanation(p)}>Page {p}</button>)}
      </details>
      <details>
        <summary>Notes ({highlights.length})</summary>
        {highlights.map((h) => (
          <button key={h.id} onClick={() => onHighlight(h)}>
            {(h.note || h.quote).slice(0, 90)}<span className="meta">Page {h.pdf_page}</span>
          </button>
        ))}
      </details>
    </nav>
  )
}
