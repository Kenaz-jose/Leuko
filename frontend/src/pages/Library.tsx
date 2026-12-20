import { type ChangeEvent, useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { type Book, type Shelf, addVideo, getBook, listBooks, setShelf, uploadBook, uploadSubtitles } from '../api/client'

const BUSY = ['ingesting', 'parsing', 'ocr', 'embedding']

const isVideo = (b: Book) => b.kind === 'video'
const openPath = (b: Book) => (isVideo(b) ? `/watch/${b.id}` : `/read/${b.id}`)
const minutes = (s?: number) => (s ? `${Math.max(1, Math.round(s / 60))} min` : '')

export default function Library() {
  const [books, setBooks] = useState<Book[]>([])
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [uploading, setUploading] = useState(false)
  const fileInput = useRef<HTMLInputElement>(null)
  const subsInput = useRef<HTMLInputElement>(null)
  const subsFor = useRef<string | null>(null)
  const [link, setLink] = useState('')
  const [addingVideo, setAddingVideo] = useState(false)

  const refresh = useCallback(async () => {
    try {
      setBooks(await listBooks())
      setError(null)
    } catch (e) {
      setError((e as Error).message)
    }
  }, [])

  useEffect(() => {
    refresh()
  }, [refresh])

  // while any book is still being processed, poll it every 2 seconds
  useEffect(() => {
    const busy = books.filter((b) => BUSY.includes(b.status))
    if (busy.length === 0) return
    const timer = setInterval(async () => {
      try {
        const fresh = await Promise.all(busy.map((b) => getBook(b.id)))
        setBooks((prev) => prev.map((b) => fresh.find((f) => f.id === b.id) ?? b))
      } catch (e) {
        setError((e as Error).message)
      }
    }, 2000)
    return () => clearInterval(timer)
  }, [books])

  async function onFile(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    setUploading(true)
    setError(null)
    setNotice(null)
    try {
      const book = await uploadBook(file)
      if (book.duplicate) {
        setNotice(
          book.shelf === 'completed'
            ? `"${book.title}" is already in your library, under Completed.`
            : `"${book.title}" is already in your library.`,
        )
      }
      await refresh()
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setUploading(false)
    }
  }

  async function onAddVideo() {
    const url = link.trim()
    if (!url || addingVideo) return
    setAddingVideo(true)
    setError(null)
    setNotice(null)
    try {
      const video = await addVideo(url)
      if (video.duplicate) setNotice(`"${video.title}" is already in your library.`)
      setLink('')
      await refresh()
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setAddingVideo(false)
    }
  }

  async function onSubtitles(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]
    e.target.value = ''
    const id = subsFor.current
    if (!file || !id) return
    setError(null)
    try {
      await uploadSubtitles(id, file)
      await refresh()
    } catch (err) {
      setError((err as Error).message)
    }
  }

  // Only a label changes: the PDF, notes and index stay where they are.
  async function moveTo(book: Book, shelf: Shelf) {
    setError(null)
    try {
      const updated = await setShelf(book.id, shelf)
      setBooks((prev) => prev.map((b) => (b.id === book.id ? { ...b, shelf: updated.shelf } : b)))
    } catch (err) {
      setError((err as Error).message)
    }
  }

  const reading = books.filter((b) => (b.shelf ?? 'reading') === 'reading')
  const completed = books.filter((b) => b.shelf === 'completed')

  function progressText(b: Book) {
    if (b.progress && b.status === 'ocr') return `Reading scanned pages… ${b.progress.done} of ${b.progress.total}`
    if (b.status === 'embedding' && b.progress) return `Indexing… ${b.progress.done} of ${b.progress.total}`
    return b.status === 'ocr' ? 'Reading scanned pages…' : 'Preparing…'
  }

  return (
    <main className="page">
      <h1>Library</h1>
      <p><Link to="/settings">Settings</Link></p>
      <input ref={fileInput} type="file" accept="application/pdf" hidden onChange={onFile} />
      <button onClick={() => fileInput.current?.click()} disabled={uploading}>
        {uploading ? 'Uploading…' : 'Add a PDF'}
      </button>

      <input ref={subsInput} type="file" accept=".srt,.vtt" hidden onChange={onSubtitles} />
      <div className="row" style={{ margin: '12px 0' }}>
        <input
          type="url"
          value={link}
          placeholder="Paste a YouTube link"
          style={{ minWidth: 280 }}
          onChange={(e) => setLink(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && onAddVideo()}
        />
        <button onClick={onAddVideo} disabled={addingVideo || !link.trim()}>
          {addingVideo ? 'Adding…' : 'Add a video'}
        </button>
      </div>

      {notice && <p className="notice">{notice}</p>}
      {error && <p className="error">{error}</p>}
      {books.length === 0 && !error && <p>No books yet. Add a PDF or paste a YouTube link to start.</p>}
      {books.length > 0 && reading.length === 0 && (
        <p>Every book is marked completed. Add a PDF, or restore one from Completed below.</p>
      )}

      <ul className="books">
        {reading.map((b) => (
          <li key={b.id}>
            <strong>{isVideo(b) ? '▶ ' : ''}{b.title}</strong>
            {isVideo(b)
              ? b.duration ? <span className="meta">{minutes(b.duration)}</span> : null
              : b.pdf_pages && <span className="meta">{b.pdf_pages} pages</span>}

            {b.status === 'ready' && (
              <>
                <Link to={openPath(b)}>Open</Link>
                {!isVideo(b) && <Link to={`/notes/${b.id}`}>Chapter notes</Link>}
                <button onClick={() => moveTo(b, 'completed')} title="Hide this book from the shelf. Nothing is deleted.">
                  Mark as completed
                </button>
              </>
            )}

            {BUSY.includes(b.status) && (
              <>
                <span className="meta">{progressText(b)}</span>
                {b.progress && <progress value={b.progress.done} max={b.progress.total} />}
              </>
            )}

            {b.status === 'error' && <span className="error">{b.error ?? 'Something went wrong.'}</span>}
            {b.status === 'error' && isVideo(b) && (
              <button onClick={() => { subsFor.current = b.id; subsInput.current?.click() }}>
                Upload subtitles (.srt / .vtt)
              </button>
            )}
          </li>
        ))}
      </ul>

      {completed.length > 0 && (
        <details className="completed">
          <summary>Completed ({completed.length})</summary>
          <ul className="books">
            {completed.map((b) => (
              <li key={b.id}>
                <strong>{isVideo(b) ? '▶ ' : ''}{b.title}</strong>
                {isVideo(b)
                  ? b.duration ? <span className="meta">{minutes(b.duration)}</span> : null
                  : b.pdf_pages && <span className="meta">{b.pdf_pages} pages</span>}
                {b.status === 'ready' && <Link to={openPath(b)}>Open</Link>}
                {b.status === 'ready' && !isVideo(b) && <Link to={`/notes/${b.id}`}>Chapter notes</Link>}
                <button onClick={() => moveTo(b, 'reading')}>Restore</button>
              </li>
            ))}
          </ul>
        </details>
      )}
    </main>
  )
}
