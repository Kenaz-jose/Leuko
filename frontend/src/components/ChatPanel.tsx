import { type KeyboardEvent, useEffect, useRef, useState } from 'react'
import { type DoubtAnswer, askDoubt } from '../api/client'
import MathText from './MathText'

interface Turn {
  id: number
  question: string
  page: number
  answer?: DoubtAnswer
  error?: string
}

interface Props {
  bookId: string
  page: number
  onGoToPage: (page: number) => void
}

export default function ChatPanel({ bookId, page, onGoToPage }: Props) {
  const [turns, setTurns] = useState<Turn[]>([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const nextId = useRef(1)
  const endRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [turns])

  async function send() {
    const question = input.trim()
    if (!question || busy) return
    const id = nextId.current++
    setTurns((t) => [...t, { id, question, page }])
    setInput('')
    setBusy(true)
    try {
      const answer = await askDoubt(bookId, question, page)
      setTurns((t) => t.map((x) => (x.id === id ? { ...x, answer } : x)))
    } catch (e) {
      setTurns((t) => t.map((x) => (x.id === id ? { ...x, error: (e as Error).message } : x)))
    } finally {
      setBusy(false)
    }
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      send()
    }
  }

  return (
    <section className="chat">
      <div className="turns">
        {turns.length === 0 && (
          <p className="meta">Ask a doubt about page {page}. Answers use this page and the rest of the book.</p>
        )}
        {turns.map((t) => (
          <div key={t.id} className="turn">
            <p className="question">
              <span className="meta">You, on pdf page {t.page}:</span> {t.question}
            </p>
            {!t.answer && !t.error && <p className="meta">Thinking…</p>}
            {t.error && <p className="error">{t.error}</p>}
            {t.answer && (
              <div className="answer">
                {t.answer.covered ? (
                  <MathText text={t.answer.answer} />
                ) : (
                  <p className="meta">{t.answer.answer}</p>
                )}
                {t.answer.covered && !t.answer.verified && (
                  <p className="warn">⚠ Could not verify this answer against the book. Check the source page.</p>
                )}
                {t.answer.covered && t.answer.uncited_sentences.length > 0 && (
                  <p className="warn">
                    ⚠ {t.answer.uncited_sentences.length} sentence(s) have no source and may come from
                    outside the book. Check them against the pages.
                  </p>
                )}
                {t.answer.sources.map((s) => (
                  <details key={s.number} className="source">
                    <summary>
                      [{s.number}] p. {s.printed_page || `pdf ${s.pdf_page}`}{' '}
                      <span className={s.verified ? 'ok' : 'error'}>
                        {s.verified ? '✓ verified' : '⚠ could not check, read the passage'}
                      </span>
                    </summary>
                    {s.quote && <blockquote>{s.quote}</blockquote>}
                    <button onClick={() => onGoToPage(s.pdf_page)}>Go to this page</button>
                    <p className="source-text">{s.text}</p>
                  </details>
                ))}
              </div>
            )}
          </div>
        ))}
        <div ref={endRef} />
      </div>

      <div className="composer">
        <textarea
          rows={2}
          value={input}
          placeholder={`Ask about page ${page}…`}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={onKeyDown}
        />
        <button onClick={send} disabled={busy || !input.trim()}>
          {busy ? '…' : 'Ask'}
        </button>
      </div>
    </section>
  )
}