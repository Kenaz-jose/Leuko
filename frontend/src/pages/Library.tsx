import { deleteBook } from '../api/client'
import { type ChangeEvent, useCallback, useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import {
  type Book, type Collection, type Shelf,
  addVideo, createCollection, deleteCollection, getBook, listBooks, listCollections,
  moveToCollection, renameCollection, setShelf, uploadBook, uploadSubtitles,
} from '../api/client'
import '../home.css'

const BUSY = ['ingesting', 'parsing', 'ocr', 'embedding']

const isVideo = (b: Book) => b.kind === 'video'
const openPath = (b: Book) => (isVideo(b) ? `/watch/${b.id}` : `/read/${b.id}`)
const minutes = (s?: number) => (s ? `${Math.max(1, Math.round(s / 60))} min` : '')

function readStored(key: string) {
  try {
    return localStorage.getItem(key)
  } catch {
    return null
  }
}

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

  const [params] = useSearchParams()
  const done = params.get('view') === 'completed'
  const [query, setQuery] = useState('')
  const tab = params.get('tab') === 'collections' ? 'collections' : 'sources'
  const [kind, setKind] = useState<'all' | 'pdf' | 'video'>('all')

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

  const known = new Set(collections.map((c) => c.id))
  const shown = books.filter((b) =>
    ((b.shelf ?? 'reading') === 'completed') === done &&
    (kind === 'all' || isVideo(b) === (kind === 'video')) &&
    b.title.toLowerCase().includes(query.trim().toLowerCase()))
  const filtering = query.trim() !== '' || kind !== 'all'

  const lastId = readStored('leuko-last')
  const last = books.find((b) => b.id === lastId && b.status === 'ready' && b.shelf !== 'completed')
  const lastPage = last && !isVideo(last) ? readStored(`reader-page:${last.id}`) : null

  function progressText(b: Book) {
    if (b.progress && b.status === 'ocr') return `Reading scanned pages… ${b.progress.done} of ${b.progress.total}`
    if (b.status === 'embedding' && b.progress) return `Indexing… ${b.progress.done} of ${b.progress.total}`
    return b.status === 'ocr' ? 'Reading scanned pages…' : 'Preparing…'
  }

  function bookRow(b: Book) {
    const size = isVideo(b) ? minutes(b.duration) : b.pdf_pages ? `${b.pdf_pages} pages` : ''
    const ready = b.status === 'ready'
    return (
      <li key={b.id} className="item">
        <span className={isVideo(b) ? 'icon video' : 'icon'} aria-hidden="true">{isVideo(b) ? '▶' : 'PDF'}</span>
        <div className="item-main">
          {ready ? <Link to={openPath(b)}>{b.title}</Link> : <strong>{b.title}</strong>}
          <span className="meta">{BUSY.includes(b.status) ? progressText(b) : size}</span>
          {BUSY.includes(b.status) && b.progress && <progress value={b.progress.done} max={b.progress.total} />}
          {b.status === 'error' && <span className="error">{b.error ?? 'Something went wrong.'}</span>}
        </div>
        {b.status === 'error' && isVideo(b) && (
          <button onClick={() => { subsFor.current = b.id; subsInput.current?.click() }}>Upload subtitles</button>
        )}
        {ready && !isVideo(b) && <Link to={`/notes/${b.id}`}>Chapter notes</Link>}
        {ready && (
          <details className="menu">
            <summary aria-label={`More actions for ${b.title}`}>⋮</summary>
            <div>
              {collections.length > 0 && (
                <select aria-label={`Move ${b.title} to a collection`} onChange={(e) => addToCollection(b, e.target.value)}
                  value={b.collection_id && known.has(b.collection_id) ? b.collection_id : ''}>
                  <option value="" disabled>Move to…</option>
                  {collections.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                  {b.collection_id && <option value="__none__">Remove from collection</option>}
                </select>
              )}
              <button onClick={() => moveTo(b, done ? 'reading' : 'completed')}>{done ? 'Restore' : 'Mark as completed'}</button>
              <button onClick={() => window.confirm(`Delete “${b.title}”? It moves to the .trash folder in your vault.`) && run(() => deleteBook(b.id))}>Delete</button>
            </div>
          </details>
        )}
      </li>
    )
  }

  return (
    <div className="lib">
    <aside className="lib-side">
      <input type="search" placeholder="Search by title" aria-label="Search by title" value={query} onChange={(e) => setQuery(e.target.value)} />
      <Link to="/library" aria-current={!done && tab === 'sources' ? 'page' : undefined}>Sources <span>{books.filter((b) => b.shelf !== 'completed').length}</span></Link>
      <Link to="/library?tab=collections" aria-current={!done && tab === 'collections' ? 'page' : undefined}>Collections <span>{collections.length}</span></Link>
      <details className="menu add">
        <summary>+ Add</summary>
        <div>
          <button onClick={() => fileInput.current?.click()} disabled={uploading}>{uploading ? 'Uploading…' : 'Upload a PDF'}</button>
          <input type="url" placeholder="Paste a YouTube link" value={link} onChange={(e) => setLink(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && onAddVideo()} />
          <button onClick={onAddVideo} disabled={addingVideo || !link.trim()}>{addingVideo ? 'Adding…' : 'Add video'}</button>
          <input maxLength={60} placeholder="Collection name" value={newName} onChange={(e) => setNewName(e.target.value)}
            onKeyDown={(e) => e.key === 'Enter' && onCreateCollection()} />
          <button onClick={onCreateCollection} disabled={!newName.trim()}>Create collection</button>
        </div>
      </details>
    </aside>
    <main className="home">
      <header className="home-top">
        <h1>{done ? 'Completed' : tab === 'collections' ? 'Collections' : 'Sources'}</h1>
      </header>
      <input ref={fileInput} type="file" accept="application/pdf" hidden onChange={onFile} />
      <input ref={subsInput} type="file" accept=".srt,.vtt" hidden onChange={onSubtitles} />
      {uploading && <p className="meta" role="status">Uploading…</p>}
      {notice && <p className="notice">{notice}</p>}
      {error && <p className="error">{error}</p>}

      {!done && last && (
        <section className="resume">
          <div>
            <span className="meta">Continue studying</span>
            <strong>{last.title}</strong>
            {lastPage && <span className="meta">Page {lastPage}</span>}
          </div>
          <Link className="primary" to={openPath(last)}>Resume</Link>
        </section>
      )}

      {(tab === 'sources' || done) && <div className="filters">
        {(['all', 'pdf', 'video'] as const).map((k) => (
          <button key={k} aria-pressed={kind === k} onClick={() => setKind(k)}>{{ all: 'All', pdf: 'PDFs', video: 'Videos' }[k]}</button>
        ))}
      </div>}

      {books.length === 0 && !error && <p>Your library is empty. Use “+ Add” to upload a PDF or paste a YouTube link.</p>}
      {(tab === 'sources' || done) && books.length > 0 && shown.length === 0 && (
        <p className="meta">{filtering ? 'Nothing matches. Clear the search or choose All.' : done ? 'Nothing is marked completed yet.' : 'Everything is marked completed.'}</p>
      )}

      {tab === 'collections' && !done && (
        <>
          {collections.length === 0 && <p>No collections yet. Use “+ Add” to create one, then add sources to it.</p>}
          <ul className="cards">
            {collections.filter((c) => c.name.toLowerCase().includes(query.trim().toLowerCase())).map((c) => {
              const count = books.filter((b) => b.collection_id === c.id).length
              return (
                <li key={c.id} className="item">
                  <span className="icon" aria-hidden="true">▤</span>
                  <div className="item-main">
                    <Link to={`/collection/${c.id}`}>{c.name}</Link>
                    <span className="meta">{count} {count === 1 ? 'source' : 'sources'}</span>
                  </div>
                  <details className="menu">
                    <summary aria-label={`More actions for ${c.name}`}>⋮</summary>
                    <div>
                      <button onClick={() => onRename(c)}>Rename</button>
                      <button onClick={() => onDelete(c)}>Delete collection</button>
                    </div>
                  </details>
                </li>
              )
            })}
          </ul>
        </>
      )}

      {(tab === 'sources' || done) && shown.length > 0 && <ul className="cards">{shown.map(bookRow)}</ul>}
    </main>
    </div>
  )
}
