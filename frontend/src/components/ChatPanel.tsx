import { type KeyboardEvent, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { type DoubtAnswer, askDoubt, listDoubts } from '../api/client'
import ConceptChips from './ConceptChips'
import MathText from './MathText'
import RelatedDoubtLink from './RelatedDoubts'

// keep in step with _SIMPLE in backend/app/agents/simple.py
const SIMPLE = /\b(simpler|simply|simplify|simplified|(easy|simple|plain|layman'?s?) (words?|terms?|way|english|language)|easier|(don'?t|do not|didn'?t|did not|can'?t|cannot|not able to) (quite )?(understand|get (it|this|that))|confus(ed|ing)|eli5)\b/i

interface Turn {
  id: number
  question: string
  page: number
  answer?: DoubtAnswer
  guess?: string
  error?: string
}

interface Props {
  bookId: string
  page: number
  onGoToPage: (page: number, quote?: string) => void
  openId?: number | null            // given: show one question at a time
  onOpen?: (id: number) => void
  onHistory?: (items: { id: number; question: string; page: number }[]) => void
  dock?: HTMLElement | null         // given (focus mode): ask from a small button placed there
  onAsked?: () => void
}

export default function ChatPanel({ bookId, page, onGoToPage, openId, onOpen, onHistory, dock, onAsked }: Props) {
  const [boxOpen, setBoxOpen] = useState(false)
  const [turns, setTurns] = useState<Turn[]>([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [pending, setPending] = useState<{ question: string; page: number } | null>(null)
  const [guess, setGuess] = useState('')
  const nextId = useRef(1)
  const endRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    let cancelled = false           // stops a duplicate load when React runs effects twice in dev
    listDoubts(bookId)
      .then((saved) => {
        if (cancelled) return
        const loaded: Turn[] = saved.map((d, i) => ({
          id: -(i + 1),
          question: d.question,
          page: d.pdf_page ?? 0,
          guess: d.guess,
          answer: {
            question: d.question,
            answer: d.answer,
            covered: d.covered,
            current_pdf_page: d.pdf_page,
            verified: d.verified,
            uncited_sentences: [],
            note: d.note,
            concepts: d.concepts,
            feedback: d.feedback,
            sources: d.sources.map((s) => ({ ...s, text: '', is_current_page: false })),
          },
        }))
        setTurns((prev) => [...loaded, ...prev])
      })
      .catch(() => {})              // the history is a bonus; the chat works without it
    return () => {
      cancelled = true
    }
  }, [bookId])

  useEffect(() => {
    endRef.current?.scrollIntoView({ block: 'nearest' })
  }, [turns, openId, pending])

  useEffect(() => {
    onHistory?.(turns.map(({ id, question, page }) => ({ id, question, page })))
  }, [turns, onHistory])

  function start() {
    const question = input.trim()
    if (!question || busy || pending) return
    setGuess('')
    setInput('')
    // someone who is stuck gets the explanation straight away, without "What do you think?"
    if (SIMPLE.test(question)) void run(question, page)
    else setPending({ question, page })
    if (dock) {
      setBoxOpen(false)
      onAsked?.()
    }
  }

  function send(withGuess: boolean) {
    if (!pending || busy) return
    setPending(null)
    void run(pending.question, pending.page, withGuess ? guess.trim() : undefined)
  }

  async function run(question: string, asked: number, mine?: string) {
    // lets "explain it more simply" know what "it" is
    const last = turns[turns.length - 1]
    const previous = last && last.id > 0 && last.page === asked ? last.question : undefined
    const id = nextId.current++
    setTurns((t) => [...t, { id, question, page: asked, guess: mine }])
    onOpen?.(id)
    setBusy(true)
    try {
      const answer = await askDoubt(bookId, question, asked, mine, previous)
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
      start()
    }
  }

  return (
    <section className="chat">
      <div className="turns">
        {(openId === undefined ? turns.length === 0 : openId === null) && !pending && (
          <p className="meta">Ask a doubt about page {page}. Saved questions appear here or in History.</p>
        )}
        {turns.filter((t) => openId === undefined || (t.id === openId && !pending)).map((t) => (
          <div key={t.id} className="turn">
            <p className="question">
              <span className="meta">You, on pdf page {t.page}:</span> {t.question}
            </p>
            {!t.answer && !t.error && <p className="meta thinking">Reading the book…</p>}
            {t.error && <p className="error">{t.error}</p>}
            {t.guess && <p className="my-guess"><strong>Your guess:</strong> {t.guess}</p>}
            {t.answer?.feedback && <p className="feedback">{t.answer.feedback}</p>}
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
                {!!t.answer.concepts?.length && <ConceptChips bookId={bookId} names={t.answer.concepts} />}
                {t.answer.related_doubts?.map((r) => (
                  <RelatedDoubtLink key={r.note} bookId={bookId} item={r} onGoToPage={onGoToPage} />
                ))}
                {t.answer.sources.map((s) => (
                  <details key={s.number} className="source">
                    <summary>
                      [{s.number}] p. {s.printed_page || `pdf ${s.pdf_page}`}{' '}
                      <span className={s.verified ? 'ok' : 'error'}>
                        {s.verified ? '✓ verified' : '⚠ could not check, read the passage'}
                      </span>
                    </summary>
                    {s.quote && <blockquote>{s.quote}</blockquote>}
                    <button onClick={() => onGoToPage(s.pdf_page, s.quote)}>Go to this page</button>
                    <p className="source-text">{s.text}</p>
                  </details>
                ))}
              </div>
            )}
          </div>
        ))}
        {pending && (
          <div className="guess-box">
            <p className="question">{pending.question}</p>
            <label>
              What do you think? A rough guess is fine.
              <textarea rows={3} autoFocus maxLength={2000} value={guess} onChange={(e) => setGuess(e.target.value)} />
            </label>
            <div className="row">
              <button onClick={() => send(true)} disabled={!guess.trim()}>Check my thinking</button>
              <button onClick={() => send(false)}>Just answer</button>
            </div>
          </div>
        )}
        <div ref={endRef} />
      </div>

      {dock && createPortal(
        boxOpen && !busy && !pending ? (
          <textarea
            rows={2}
            autoFocus
            aria-label={`Ask about page ${page}`}
            placeholder={`Ask about page ${page}… (Enter to send, Esc to close)`}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => (e.key === 'Escape' ? setBoxOpen(false) : onKeyDown(e))}
          />
        ) : (
          // while a doubt is in progress the button reopens the sidebar
          <button onClick={() => (busy || pending ? onAsked?.() : setBoxOpen(true))}>
            {busy ? 'Answering…' : pending ? 'Finish your doubt' : 'Ask doubt'}
          </button>
        ),
        dock,
      )}

      <div className="composer" hidden={!!dock}>
        <textarea
          rows={2}
          value={input}
          placeholder={`Ask about page ${page}…`}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={onKeyDown}
        />
        <button onClick={start} disabled={busy || !!pending || !input.trim()}>
          {busy ? '…' : 'Ask'}
        </button>
      </div>
    </section>
  )
}