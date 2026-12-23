import BackLink from '../components/BackLink'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { type Book, type PageExplanation, getBook, getExplanation, listHighlights, removeHighlight, saveHighlight, saveHighlightNote, type Highlight, listExplainedPages } from '../api/client'
import ChatPanel from '../components/ChatPanel'
import ExplanationPanel from '../components/ExplanationPanel'
import HighlightsPanel from '../components/HighlightsPanel'
import PdfViewer from '../components/PdfViewer'
import HistoryBar from '../components/HistoryBar'
import '../study.css'

const savedKey = (id: string) => `reader-page:${id}`

function readSavedPage(id: string): number {
  try {
    const n = Number(localStorage.getItem(savedKey(id)))
    return Number.isInteger(n) && n >= 1 ? n : 1
  } catch {
    return 1
  }
}

export default function Reader() {
  const { bookId = '' } = useParams()
  const [book, setBook] = useState<Book | null>(null)
  const [bookError, setBookError] = useState<string | null>(null)
  const [pageCount, setPageCount] = useState(0)
  const [page, setPage] = useState(() => readSavedPage(bookId))
  const [pageText, setPageText] = useState(String(page))
  const [explanations, setExplanations] = useState<Record<number, PageExplanation>>({})
  const [loading, setLoading] = useState<number[]>([])
  const [errors, setErrors] = useState<Record<number, string>>({})
  const [tab, setTab] = useState<'explain' | 'doubts' | 'highlights'>('explain')
  const [mark, setMark] = useState<{ page: number; quote: string } | null>(null)
  const [highlights, setHighlights] = useState<Highlight[]>([])
  const [focus, setFocus] = useState(false)
  const [answering, setAnswering] = useState(false) // focus mode: is the answer sidebar open
  const [dock, setDock] = useState<HTMLDivElement | null>(null) // focus mode: where the ask button sits
  const [scrolling, setScrolling] = useState(false)
  const scrollTimer = useRef(0)
  const [history, setHistory] = useState(false)
  const [asked, setAsked] = useState<{ id: number; question: string; page: number }[]>([])
  const [openId, setOpenId] = useState<number | null>(null)
  const [explained, setExplained] = useState<number[]>([])
  const paneRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    getBook(bookId).then(setBook).catch((e: Error) => setBookError(e.message))
  }, [bookId])

  useEffect(() => {
    listHighlights(bookId).then(setHighlights).catch(() => {})
  }, [bookId])

  useEffect(() => {
    listExplainedPages(bookId).then(setExplained).catch(() => {})
  }, [bookId, explanations])

  const goTo = useCallback(
    (n: number) => {
      if (!Number.isFinite(n)) return
      const max = pageCount || Number.MAX_SAFE_INTEGER
      setPage(Math.min(Math.max(1, Math.round(n)), max))
    },
    [pageCount],
  )

  useEffect(() => {
    setPageText(String(page))
    paneRef.current?.scrollTo(0, 0)
    try {
      localStorage.setItem(savedKey(bookId), String(page))
    } catch {
      // storage can be unavailable (private mode); the reader works without it
    }
  }, [bookId, page])

  useEffect(() => {
    if (pageCount && page > pageCount) setPage(pageCount)
  }, [pageCount, page])

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      const tag = (e.target as HTMLElement).tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA') return
      if (e.key === 'ArrowRight') goTo(page + 1)
      if (e.key === 'ArrowLeft') goTo(page - 1)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [page, goTo])

  const explain = useCallback(
    async (target: number, refresh: boolean) => {
      setLoading((l) => (l.includes(target) ? l : [...l, target]))
      setErrors((prev) => {
        const next = { ...prev }
        delete next[target]
        return next
      })
      try {
        const result = await getExplanation(bookId, target, refresh)
        setExplanations((m) => ({ ...m, [target]: result }))
      } catch (e) {
        setErrors((m) => ({ ...m, [target]: (e as Error).message }))
      } finally {
        setLoading((l) => l.filter((p) => p !== target))
      }
    },
    [bookId],
  )

  function commitPageText() {
    const n = Math.round(Number(pageText))
    if (!Number.isFinite(n) || n < 1) {
      setPageText(String(page))
      return
    }
    goTo(n)
    setPageText(String(pageCount ? Math.min(n, pageCount) : n))
  }

  if (bookError) {
    return (
      <main className="page">
        <p className="error">{bookError}</p>
        <BackLink />
      </main>
    )
  }
  if (!book) {
    return <main className="page"><p>Loading…</p></main>
  }
  if (book.status !== 'ready') {
    return (
      <main className="page">
        <p>This book is still being prepared (status: {book.status}).</p>
        <BackLink />
      </main>
    )
  }

  return (
    <div className="reader">
      <header className="reader-bar">
        <BackLink />
        <strong className="reader-title">{book.title}</strong>
        <div className="pager">
          <input
            type="number"
            aria-label="Page number"
            min={1}
            max={pageCount || undefined}
            value={pageText}
            onChange={(e) => setPageText(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && commitPageText()}
            onBlur={commitPageText}
          />
          <span className="meta">/ {pageCount || '…'}</span>
        </div>
        <button aria-pressed={history} onClick={() => setHistory((h) => !h)}>History</button>
        <Link className="tool" to={`/notes/${bookId}`}>Chapter notes</Link>
        <button aria-pressed={focus} onClick={() => { setFocus((f) => !f); setAnswering(false) }}>{focus ? 'Show panel' : 'Focus on page'}</button>
      </header>

      <div className={`reader-body${focus ? ' focus' : ''}${focus && answering ? ' answering' : ''}${history ? ' with-history' : ''}`}>
        {history && (
          <HistoryBar questions={asked} explained={explained} highlights={highlights}
            onQuestion={(q) => { setFocus(false); setTab('doubts'); setOpenId(q.id); if (q.page) goTo(q.page) }}
            onExplanation={(p) => { setFocus(false); setTab('explain'); goTo(p); explain(p, false) }}
            onHighlight={(h) => { setMark({ page: h.pdf_page, quote: h.quote }); goTo(h.pdf_page) }} />
        )}
        <div className="pdf-stage">
        <button className="turn-page prev" onClick={() => goTo(page - 1)} disabled={page <= 1} aria-label="Previous page">‹</button>
        <div className="pdf-pane" ref={paneRef} onScroll={() => {
          setScrolling(true)
          window.clearTimeout(scrollTimer.current)
          scrollTimer.current = window.setTimeout(() => setScrolling(false), 700)
        }}>
          <PdfViewer url={`/api/books/${bookId}/pdf`} page={page} quote={mark?.page === page ? mark.quote : undefined}
            saved={highlights.filter((h) => h.pdf_page === page).map((h) => h.quote)}
            onHighlight={(text) => saveHighlight(bookId, page, text).then((h) => setHighlights((hs) => [...hs.filter((x) => x.id !== h.id), h])).catch((e: Error) => alert(e.message))}
            onPageCount={setPageCount} />
        </div>
        <button className="turn-page next" onClick={() => goTo(page + 1)} disabled={pageCount > 0 && page >= pageCount} aria-label="Next page">›</button>
        {focus && <div ref={setDock} className={`ask-dock${scrolling ? ' faded' : ''}`} />}
        </div>
        <aside className="side-pane" hidden={focus && !answering}>
          {focus && (
            <div className="answer-head">
              <strong>Your doubt</strong>
              <button onClick={() => setAnswering(false)}>Close</button>
            </div>
          )}
          <div className="tabs" role="tablist" hidden={focus}>
            <button role="tab" aria-selected={tab === 'explain'} onClick={() => setTab('explain')}>Explain</button>
            <button role="tab" aria-selected={tab === 'doubts'} onClick={() => setTab('doubts')}>Ask</button>
            <button role="tab" aria-selected={tab === 'highlights'} onClick={() => setTab('highlights')}>Notes{highlights.length > 0 && ` (${highlights.length})`}</button>
          </div>
          <div className="tab-body" hidden={focus || tab !== 'explain'}>
          <ExplanationPanel
            page={page}
            onShowQuote={(quote) => setMark({ page, quote })}
            explanation={explanations[page]}
            loading={loading.includes(page)}
            error={errors[page]}
            onExplain={(refresh) => explain(page, refresh)}
          />
          </div>
          <div className="tab-body" hidden={!focus && tab !== 'doubts'}>
            <ChatPanel key={bookId} bookId={bookId} page={page} openId={openId} onOpen={setOpenId} onHistory={setAsked} dock={focus ? dock : null} onAsked={() => setAnswering(true)} onGoToPage={(p, quote) => {
              setMark(quote ? { page: p, quote } : null)
              goTo(p)
            }} />
          </div>
          <div className="tab-body" hidden={focus || tab !== 'highlights'}>
            <HighlightsPanel
              items={highlights}
              onGo={(h) => { setMark({ page: h.pdf_page, quote: h.quote }); goTo(h.pdf_page) }}
              onNote={(h, note) => saveHighlightNote(bookId, h.id, note).then(() => setHighlights((hs) => hs.map((x) => (x.id === h.id ? { ...x, note } : x)))).catch((e: Error) => alert(e.message))}
              onDelete={(h) => removeHighlight(bookId, h.id).then(() => setHighlights((hs) => hs.filter((x) => x.id !== h.id))).catch((e: Error) => alert(e.message))}
            />
          </div>
        </aside>
      </div>
    </div>
  )
}