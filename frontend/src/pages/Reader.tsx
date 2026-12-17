import { useCallback, useEffect, useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { type Book, type PageExplanation, getBook, getExplanation } from '../api/client'
import ChatPanel from '../components/ChatPanel'
import ExplanationPanel from '../components/ExplanationPanel'
import PdfViewer from '../components/PdfViewer'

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
  const [tab, setTab] = useState<'explain' | 'doubts'>('explain')
  const [mark, setMark] = useState<{ page: number; quote: string } | null>(null)
  const paneRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    getBook(bookId).then(setBook).catch((e: Error) => setBookError(e.message))
  }, [bookId])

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
        <Link to="/">← Library</Link>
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
        <Link to="/">← Library</Link>
      </main>
    )
  }

  return (
    <div className="reader">
      <header className="reader-bar">
        <Link to="/">← Library</Link>
        <strong className="reader-title">{book.title}</strong>
        <div className="pager">
          <button onClick={() => goTo(page - 1)} disabled={page <= 1} aria-label="Previous page">‹</button>
          <input
            type="number"
            min={1}
            max={pageCount || undefined}
            value={pageText}
            onChange={(e) => setPageText(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && commitPageText()}
            onBlur={commitPageText}
          />
          <span className="meta">/ {pageCount || '…'}</span>
          <button onClick={() => goTo(page + 1)} disabled={pageCount > 0 && page >= pageCount} aria-label="Next page">›</button>
        </div>
      </header>

      <div className="reader-body">
        <div className="pdf-pane" ref={paneRef}>
          <PdfViewer url={`/api/books/${bookId}/pdf`} page={page} quote={mark?.page === page ? mark.quote : undefined} onPageCount={setPageCount} />
        </div>
        <aside className="side-pane">
          <div className="tabs" role="tablist">
            <button role="tab" aria-selected={tab === 'explain'} onClick={() => setTab('explain')}>Explain</button>
            <button role="tab" aria-selected={tab === 'doubts'} onClick={() => setTab('doubts')}>Doubts</button>
          </div>
          <div className="tab-body" hidden={tab !== 'explain'}>
          <ExplanationPanel
            page={page}
            explanation={explanations[page]}
            loading={loading.includes(page)}
            error={errors[page]}
            onExplain={(refresh) => explain(page, refresh)}
          />
          </div>
          <div className="tab-body" hidden={tab !== 'doubts'}>
            <ChatPanel bookId={bookId} page={page} onGoToPage={(p, quote) => {
              setMark(quote ? { page: p, quote } : null)
              goTo(p)
            }} />
          </div>
        </aside>
      </div>
    </div>
  )
}