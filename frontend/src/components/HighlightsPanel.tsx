import { useState } from 'react'
import type { Highlight } from '../api/client'

interface Props {
  items: Highlight[]
  onGo: (h: Highlight) => void
  onNote: (h: Highlight, note: string) => void
  onDelete: (h: Highlight) => void
}

export default function HighlightsPanel({ items, onGo, onNote, onDelete }: Props) {
  const [drafts, setDrafts] = useState<Record<string, string>>({})
  if (items.length === 0) {
    return <p className="meta">Select a sentence in the book and press Highlight. It is saved to the chapter.</p>
  }
  const chapters = [...new Set(items.map((h) => h.chapter))]
  return (
    <div>
      {chapters.map((c) => (
        <section key={c}>
          <h3>{c}</h3>
          {items.filter((h) => h.chapter === c).map((h) => (
            <div key={h.id} className="highlight-item">
              <p className="meta">PDF page {h.pdf_page} · printed {h.printed_page || '?'}</p>
              <blockquote onClick={() => onGo(h)}>{h.quote}</blockquote>
              <input
                placeholder="Why does this matter? (optional)"
                value={drafts[h.id] ?? h.note}
                onChange={(e) => setDrafts({ ...drafts, [h.id]: e.target.value })}
                onBlur={() => drafts[h.id] !== undefined && drafts[h.id] !== h.note && onNote(h, drafts[h.id])}
              />
              <button onClick={() => onDelete(h)}>Remove</button>
            </div>
          ))}
        </section>
      ))}
    </div>
  )
}
