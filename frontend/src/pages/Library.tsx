import { type ChangeEvent, useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { type Book, getBook, listBooks, uploadBook } from '../api/client'

const BUSY = ['ingesting', 'parsing', 'ocr', 'embedding']

export default function Library() {
  const [books, setBooks] = useState<Book[]>([])
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [uploading, setUploading] = useState(false)
  const fileInput = useRef<HTMLInputElement>(null)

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
      if (book.duplicate) setNotice(`"${book.title}" is already in your library.`)
      await refresh()
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setUploading(false)
    }
  }

  return (
    <main className="page">
      <h1>Library</h1>
      <p><Link to="/settings">Settings</Link></p>
      <input ref={fileInput} type="file" accept="application/pdf" hidden onChange={onFile} />
      <button onClick={() => fileInput.current?.click()} disabled={uploading}>
        {uploading ? 'Uploading…' : 'Add a PDF'}
      </button>

      {notice && <p className="notice">{notice}</p>}
      {error && <p className="error">{error}</p>}
      {books.length === 0 && !error && <p>No books yet. Add a PDF to start.</p>}

      <ul className="books">
        {books.map((b) => (
          <li key={b.id}>
            <strong>{b.title}</strong>
            {b.pdf_pages && <span className="meta">{b.pdf_pages} pages</span>}

            {b.status === 'ready' && <Link to={`/read/${b.id}`}>Open</Link>}

            {BUSY.includes(b.status) && (
              <>
                <span className="meta">
                  {b.progress && b.status === 'ocr'
                    ? `Reading scanned pages… ${b.progress.done} of ${b.progress.total}`
                    : b.status === 'embedding' && b.progress
                      ? `Indexing… ${b.progress.done} of ${b.progress.total}`
                      : b.status === 'ocr' ? 'Reading scanned pages…' : 'Preparing…'}
                </span>
                {b.progress && <progress value={b.progress.done} max={b.progress.total} />}
              </>
            )}

            {b.status === 'error' && <span className="error">{b.error ?? 'Something went wrong.'}</span>}
          </li>
        ))}
      </ul>
    </main>
  )
}