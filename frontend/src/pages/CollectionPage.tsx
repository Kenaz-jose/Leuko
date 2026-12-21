import { type KeyboardEvent, useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  type Bridge, type BridgeResult, type CollectionAnswer, type CollectionDetail, type CollectionSource,
  acceptBridge, askCollection, dismissBridge, findBridges, getCollection, refreshCollectionNotes, undoBridge,
} from '../api/client'
import MathText from '../components/MathText'
import '../collections.css'

interface Turn {
  id: number
  question: string
  answer?: CollectionAnswer
  error?: string
}

export default function CollectionPage() {
  const { collectionId = '' } = useParams()
  const navigate = useNavigate()
  const [data, setData] = useState<CollectionDetail | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [turns, setTurns] = useState<Turn[]>([])
  const [input, setInput] = useState('')
  const [busy, setBusy] = useState(false)
  const [bridgeResult, setBridgeResult] = useState<BridgeResult | null>(null)
  const [bridgeBusy, setBridgeBusy] = useState(false)
  const [bridgeError, setBridgeError] = useState<string | null>(null)
  const [weak, setWeak] = useState(false)
  const [decided, setDecided] = useState<Record<string, 'linked' | 'dismissed'>>({})
  const nextId = useRef(1)
  const endRef = useRef<HTMLDivElement>(null)

  const load = useCallback(() => {
    getCollection(collectionId).then(setData).catch((e: Error) => setError(e.message))
  }, [collectionId])

  useEffect(() => {
    load()
  }, [load])
  useEffect(() => {
    // block body on purpose: an effect must return nothing or a cleanup function
    endRef.current?.scrollIntoView({ block: 'nearest' })
  }, [turns])

  async function ask() {
    const question = input.trim()
    if (!question || busy) return
    const id = nextId.current++
    setInput('')
    setTurns((t) => [...t, { id, question }])
    setBusy(true)
    try {
      const answer = await askCollection(collectionId, question)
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
      ask()
    }
  }

  async function refreshNotes() {
    setNotice(null)
    try {
      const r = await refreshCollectionNotes(collectionId)
      setNotice(`Obsidian notes updated: ${r.materials} materials, ${r.shared_concepts} shared concepts.`)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const pairKey = (b: Bridge) => `${b.a.id}||${b.b.id}`

  async function loadBridges(useWeak: boolean) {
    setBridgeBusy(true)
    setBridgeError(null)
    try {
      setBridgeResult(await findBridges(collectionId, useWeak ? 0.5 : undefined))
      setDecided({})
      setWeak(useWeak)
    } catch (e) {
      setBridgeError((e as Error).message)
    } finally {
      setBridgeBusy(false)
    }
  }

  async function decide(b: Bridge, action: 'link' | 'dismiss' | 'undo') {
    setBridgeError(null)
    try {
      if (action === 'link') await acceptBridge(collectionId, b.a.id, b.b.id)
      if (action === 'dismiss') await dismissBridge(collectionId, b.a.id, b.b.id)
      if (action === 'undo') await undoBridge(collectionId, b.a.id, b.b.id)
      setDecided((d) => {
        const next = { ...d }
        if (action === 'undo') delete next[pairKey(b)]
        else next[pairKey(b)] = action === 'link' ? 'linked' : 'dismissed'
        return next
      })
    } catch (e) {
      setBridgeError((e as Error).message)
    }
  }

  function open(s: CollectionSource) {
    if (s.kind === 'video') {
      navigate(`/watch/${s.book_id}${s.start != null ? `?t=${Math.floor(s.start)}` : ''}`)
      return
    }
    try {
      localStorage.setItem(`reader-page:${s.book_id}`, String(s.pdf_page)) // the reader opens on the saved page
    } catch {
      // without storage the book simply opens where it was last left
    }
    navigate(`/read/${s.book_id}`)
  }

  if (error && !data) {
    return (
      <main className="page">
        <p className="error">{error}</p>
        <Link to="/">← Library</Link>
      </main>
    )
  }
  if (!data) return <main className="page"><p>Loading…</p></main>

  const ready = data.members.filter((m) => m.status === 'ready')

  return (
    <main className="page collection-page">
      <p><Link to="/">← Library</Link></p>
      <h1>{data.name}</h1>
      {error && <p className="error">{error}</p>}
      {notice && <p className="notice">{notice}</p>}

      <section>
        <h2>Materials</h2>
        {data.members.length === 0 && (
          <p className="meta">Nothing here yet. In the Library, use "Move to…" on a book or video.</p>
        )}
        <ul className="books">
          {data.members.map((m) => (
            <li key={m.id}>
              <strong>{m.kind === 'video' ? '▶ ' : ''}{m.title}</strong>
              <span className="meta">
                {m.kind === 'video'
                  ? m.duration ? `${Math.max(1, Math.round(m.duration / 60))} min` : 'video'
                  : m.pdf_pages ? `${m.pdf_pages} pages` : 'PDF'}
              </span>
              {m.status === 'ready'
                ? <Link to={m.kind === 'video' ? `/watch/${m.id}` : `/read/${m.id}`}>Open</Link>
                : <span className="meta">{m.status}</span>}
            </li>
          ))}
        </ul>
        <button onClick={refreshNotes} title="Writes the collection note and shared-concept notes into your Obsidian vault">
          Update Obsidian notes
        </button>
      </section>

      <section className="bridges">
        <h2>Ideas that may connect</h2>
        <p className="meta">
          Finds concept notes from different materials that describe a similar idea but are not linked yet.
          Nothing is linked until you say so. A link adds a "Related" section at the end of both notes.
        </p>
        <button onClick={() => loadBridges(false)} disabled={bridgeBusy}>
          {bridgeBusy ? 'Comparing your notes…' : bridgeResult ? 'Look again' : 'Find connections'}
        </button>
        {bridgeError && <p className="error">{bridgeError}</p>}
        {bridgeResult && bridgeResult.material_count < 2 && (
          <p className="meta">
            Concept notes from at least two materials are needed. Right now they come from{' '}
            {bridgeResult.material_count} ({bridgeResult.concept_count} notes).
          </p>
        )}
        {bridgeResult && bridgeResult.material_count >= 2 && bridgeResult.bridges.length === 0 && (
          <p className="meta">
            No new connections found among {bridgeResult.concept_count} concept notes.{' '}
            {!weak && <button onClick={() => loadBridges(true)} disabled={bridgeBusy}>Show weaker matches</button>}
          </p>
        )}
        {bridgeResult?.bridges.map((b) => {
          const state = decided[pairKey(b)]
          return (
            <div key={pairKey(b)} className={state ? 'bridge done' : 'bridge'}>
              <div className="bridge-sides">
                {[b.a, b.b].map((side) => (
                  <div key={side.id}>
                    <strong>{side.name}</strong>
                    <span className="meta"> · {side.material}</span>
                    <p className="source-text">{side.excerpt}…</p>
                  </div>
                ))}
              </div>
              <div className="bridge-actions">
                <span className="meta">closeness {Math.round(b.score * 100)}%</span>
                {!state && (
                  <>
                    <button onClick={() => decide(b, 'link')}>Link them</button>
                    <button onClick={() => decide(b, 'dismiss')}>Not related</button>
                  </>
                )}
                {state === 'linked' && (
                  <>
                    <span className="ok">✓ Linked in Obsidian</span>
                    <button onClick={() => decide(b, 'undo')}>Undo</button>
                  </>
                )}
                {state === 'dismissed' && <span className="meta">Won't be suggested again</span>}
              </div>
            </div>
          )
        })}
      </section>

      <section className="collection-chat">
        <h2>Ask across this collection</h2>
        <p className="meta">
          Answers draw on all {ready.length} ready material{ready.length === 1 ? '' : 's'} and say which one each
          fact came from. Each question is saved as a note in the collection folder.
        </p>
        <div className="turns">
          {turns.map((t) => (
            <div key={t.id} className="turn">
              <p className="question">{t.question}</p>
              {!t.answer && !t.error && <p className="meta thinking">Searching every material…</p>}
              {t.error && <p className="error">{t.error}</p>}
              {t.answer && (
                <div className="answer">
                  {t.answer.covered ? <MathText text={t.answer.answer} /> : <p className="meta">{t.answer.answer}</p>}
                  {t.answer.warnings.map((w) => (
                    <p key={w} className="warn">⚠ {w}</p>
                  ))}
                  {t.answer.covered && !t.answer.verified && (
                    <p className="warn">
                      ⚠{' '}
                      {t.answer.reason === 'no_evidence'
                        ? 'The model did not quote its evidence, so nothing could be checked. Read the sources yourself.'
                        : 'The quoted evidence was not found in the sources. Read them before trusting this answer.'}
                    </p>
                  )}
                  {t.answer.covered && t.answer.uncited_sentences.length > 0 && (
                    <p className="warn">⚠ {t.answer.uncited_sentences.length} sentence(s) have no source. Check them.</p>
                  )}
                  {t.answer.sources.map((s) => (
                    <details key={s.number} className="source">
                      <summary>
                        [{s.number}] {s.book_title} · {s.kind === 'video' ? `at ${s.label}` : `p. ${s.label}`}{' '}
                        <span className={s.verified ? 'ok' : 'error'}>{s.verified ? '✓ verified' : '⚠ could not check'}</span>
                      </summary>
                      {s.quote && <blockquote>{s.quote}</blockquote>}
                      <button onClick={() => open(s)}>
                        {s.kind === 'video' ? 'Watch at this moment' : 'Go to this page'}
                      </button>
                      <p className="source-text">{s.text}</p>
                    </details>
                  ))}
                  {t.answer.retrieved.length > 0 && (
                    <details className="source">
                      <summary>What the model was given ({t.answer.retrieved.length} excerpts)</summary>
                      {t.answer.queries.length > 1 && (
                        <p className="meta">Searched for: {t.answer.queries.join(' · ')}</p>
                      )}
                      {t.answer.unmatched_quotes.map((q) => (
                        <p key={q} className="warn">The model quoted this, but it is not in any excerpt: "{q}"</p>
                      ))}
                      <ul>
                        {t.answer.retrieved.map((r) => (
                          <li key={r.number}>
                            [{r.number}] <strong>{r.book_title}</strong> · {r.kind === 'video' ? `at ${r.label}` : `p. ${r.label}`}
                            <span className="meta"> · distance {r.distance}</span>
                            <br />
                            <span className="source-text">{r.preview}…</span>
                          </li>
                        ))}
                      </ul>
                    </details>
                  )}
                  {t.answer.notes_error && <p className="warn">⚠ {t.answer.notes_error}</p>}
                  {t.answer.note && <p className="meta">Saved in your vault: {t.answer.note}</p>}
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
            placeholder={ready.length ? 'Ask a question about this subject…' : 'Add a ready material first'}
            disabled={!ready.length}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={onKeyDown}
          />
          <button onClick={ask} disabled={busy || !input.trim() || !ready.length}>{busy ? '…' : 'Ask'}</button>
        </div>
      </section>
    </main>
  )
}
