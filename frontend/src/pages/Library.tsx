import { type ChangeEvent, useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  type Book, type Collection, type Shelf,
  addVideo, createCollection, deleteCollection, getBook, listBooks, listCollections,
  moveToCollection, renameCollection, setShelf, uploadBook, uploadSubtitles,
} from '../api/client'
import '../collections.css'

const BUSY = ['ingesting', 'parsing', 'ocr', 'embedding']

const isVideo = (b: Book) => b.kind === 'video'
const openPath = (b: Book) => (isVideo(b) ? `/watch/${b.id}` : `/read/${b.id}`)
const minutes = (s?: number) => (s ? `${Math.max(1, Math.round(s / 60))} min` : '')

export default function Library() {
  const [books, setBooks] = useState<Book[]>([])
  const [collections, setCollections] = useState<Collection[]>([])
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [uploading, setUploading] = useState(false)
  const fileInput = useRef<HTMLInputElement>(null)
  const subsInput = useRef<HTMLInputElement>(null)
  const subsFor = useRef<string | null>(null)
  const [link, setLink] = useState('')
  const [addingVideo, setAddingVideo] = useState(false)
  const [newName, setNewName] = useState('')

  const refresh = useCallback(async () => {
    try {
      setBooks(await listBooks())
      setError(null)
    } catch (e) {
      setError((e as Error).message)
      return
    }
    // Collections are a bonus: if they fail, every book still shows.
    try {
      setCollections(await listCollections())
    } catch {
      setCollections([])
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

  async function run(action: () => Promise<unknown>) {
    setError(null)
    setNotice(null)
    try {
      await action()
      await refresh()
    } catch (err) {
      setError((err as Error).message)
    }
  }

  async function onFile(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]
    e.target.value = ''
    if (!file) return
    setUploading(true)
    await run(async () => {
      const book = await uploadBook(file)
      if (book.duplicate) {
        setNotice(
          book.shelf === 'completed'
            ? `"${book.title}" is already in your library, under Completed.`
            : `"${book.title}" is already in your library.`,
        )
      }
    })
    setUploading(false)
  }

  async function onAddVideo() {
    const url = link.trim()
    if (!url || addingVideo) return
    setAddingVideo(true)
    await run(async () => {
      const video = await addVideo(url)
      if (video.duplicate) setNotice(`"${video.title}" is already in your library.`)
      setLink('')
    })
    setAddingVideo(false)
  }

  async function onSubtitles(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0]
    e.target.value = ''
    const id = subsFor.current
    if (file && id) await run(() => uploadSubtitles(id, file))
  }

  const moveTo = (book: Book, shelf: Shelf) =>
    run(async () => {
      const updated = await setShelf(book.id, shelf)
      setBooks((prev) => prev.map((b) => (b.id === book.id ? { ...b, shelf: updated.shelf } : b)))
    })

  const addToCollection = (book: Book, collectionId: string) =>
    run(() => moveToCollection(book.id, collectionId && collectionId !== '__none__' ? collectionId : null))

  const onCreateCollection = () =>
    run(async () => {
      if (!newName.trim()) return
      await createCollection(newName)
      setNewName('')
    })

  const onRename = (c: Collection) => {
    const name = window.prompt('Rename collection', c.name)
    if (name && name.trim() !== c.name) run(() => renameCollection(c.id, name))
  }

  const onDelete = (c: Collection) => {
    if (window.confirm(`Delete the collection "${c.name}"? Its materials and notes are kept; they just stop being grouped.`)) {
      run(() => deleteCollection(c.id))
    }
  }

  const reading = books.filter((b) => (b.shelf ?? 'reading') === 'reading')
  const completed = books.filter((b) => b.shelf === 'completed')
  const known = new Set(collections.map((c) => c.id))
  const ungrouped = reading.filter((b) => !b.collection_id || !known.has(b.collection_id))

  function progressText(b: Book) {
    if (b.progress && b.status === 'ocr') return `Reading scanned pages… ${b.progress.done} of ${b.progress.total}`
    if (b.status === 'embedding' && b.progress) return `Indexing… ${b.progress.done} of ${b.progress.total}`
    return b.status === 'ocr' ? 'Reading scanned pages…' : 'Preparing…'
  }

  function sizeText(b: Book) {
    if (isVideo(b)) return b.duration ? <span className="meta">{minutes(b.duration)}</span> : null
    return b.pdf_pages ? <span className="meta">{b.pdf_pages} pages</span> : null
  }

  function bookRow(b: Book) {
    return (
      <li key={b.id}>
        <strong>{isVideo(b) ? '▶ ' : ''}{b.title}</strong>
        {sizeText(b)}

        {b.status === 'ready' && (
          <>
            <Link to={openPath(b)}>Open</Link>
            {!isVideo(b) && <Link to={`/notes/${b.id}`}>Chapter notes</Link>}
            <select
              className="move-select"
              aria-label={`Move ${b.title} to a collection`}
              value={b.collection_id && known.has(b.collection_id) ? b.collection_id : ''}
              onChange={(e) => addToCollection(b, e.target.value)}
              disabled={collections.length === 0}
              title={collections.length === 0 ? 'Create a collection first' : 'Group this with related materials'}
            >
              <option value="" disabled>Move to…</option>
              {collections.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              {b.collection_id && <option value="__none__">— remove from collection —</option>}
            </select>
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
    )
  }

  return (
    <main className="page">
      <h1>Library</h1>
      <p><Link to="/settings">Settings</Link></p>
      <input ref={fileInput} type="file" accept="application/pdf" hidden onChange={onFile} />
      <input ref={subsInput} type="file" accept=".srt,.vtt" hidden onChange={onSubtitles} />
      <button onClick={() => fileInput.current?.click()} disabled={uploading}>
        {uploading ? 'Uploading…' : 'Add a PDF'}
      </button>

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

      <div className="row" style={{ margin: '12px 0' }}>
        <input
          value={newName}
          maxLength={60}
          placeholder="New collection, e.g. Physics"
          onChange={(e) => setNewName(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && onCreateCollection()}
        />
        <button onClick={onCreateCollection} disabled={!newName.trim()}>Create collection</button>
      </div>

      {notice && <p className="notice">{notice}</p>}
      {error && <p className="error">{error}</p>}
      {books.length === 0 && !error && <p>No books yet. Add a PDF or paste a YouTube link to start.</p>}

      {collections.map((c) => {
        const mine = reading.filter((b) => b.collection_id === c.id)
        const hidden = books.filter((b) => b.collection_id === c.id && b.shelf === 'completed').length
        return (
          <section key={c.id} className="collection-block">
            <header>
              <h2>{c.name}</h2>
              <Link to={`/collection/${c.id}`}>Open collection</Link>
              <button onClick={() => onRename(c)}>Rename</button>
              <button onClick={() => onDelete(c)}>Delete</button>
            </header>
            {mine.length === 0 && (
              <p className="empty">
                {hidden ? 'Everything here is marked completed.' : 'Empty. Use "Move to…" on a book or video below.'}
              </p>
            )}
            <ul className="books">{mine.map(bookRow)}</ul>
            {hidden > 0 && mine.length > 0 && <p className="meta">{hidden} completed material(s) also belong here.</p>}
          </section>
        )
      })}

      {collections.length > 0 && ungrouped.length > 0 && <h2>Not in a collection</h2>}
      {books.length > 0 && reading.length === 0 && (
        <p>Every book is marked completed. Add a PDF, or restore one from Completed below.</p>
      )}
      <ul className="books">{ungrouped.map(bookRow)}</ul>

      {completed.length > 0 && (
        <details className="completed">
          <summary>Completed ({completed.length})</summary>
          <ul className="books">
            {completed.map((b) => (
              <li key={b.id}>
                <strong>{isVideo(b) ? '▶ ' : ''}{b.title}</strong>
                {sizeText(b)}
                {b.collection_id && known.has(b.collection_id) && (
                  <span className="chip">{collections.find((c) => c.id === b.collection_id)?.name}</span>
                )}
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