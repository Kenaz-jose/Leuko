import AddSources from '../components/AddSources'
import BackLink from '../components/BackLink'
import ConceptMap from '../components/ConceptMap'
import { type KeyboardEvent, useCallback, useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  type Bridge, type BridgeResult, type CollectionAnswer, type CollectionDetail, type CollectionSource,
  type ExploreNote, type ExploreResult, type StartingPoint,
  acceptBridge, askCollection, dismissBridge, exploreConnections, findBridges, getCollection,
  getStartingPoints, refreshCollectionNotes, undoBridge,
} from '../api/client'
import MathText from '../components/MathText'
import '../collections.css'
import '../home.css'

interface Turn {
  id: number
  question: string
  answer?: CollectionAnswer
  error?: string
}

type IdeasView = 'map' | 'bridges' | 'explore'

// With "ideas" set, this is the body of the Ideas page: only that tool shows, and the others keep their state.
export default function CollectionPage({ ideas }: { ideas?: { id: string; view: IdeasView } }) {
  const params = useParams()
  const collectionId = ideas?.id ?? params.collectionId ?? ''
  const [sourceQuery, setSourceQuery] = useState('')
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
  const [points, setPoints] = useState<{ concepts: StartingPoint[]; doubts: StartingPoint[] } | null>(null)
  const [pick, setPick] = useState('')
  const [typed, setTyped] = useState('')
  const [explored, setExplored] = useState<ExploreResult | null>(null)
  const [trail, setTrail] = useState<{ kind: 'concept' | 'doubt' | 'text'; ref: string; label: string }[]>([])
  const [exploring, setExploring] = useState(false)
  const [exploreError, setExploreError] = useState<string | null>(null)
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

  useEffect(() => {
    getStartingPoints(collectionId).then(setPoints).catch(() => setPoints(null))
  }, [collectionId, turns.length])

  async function go(kind: 'concept' | 'doubt' | 'text', ref: string, label: string, keepTrail = false) {
    setExploring(true)
    setExploreError(null)
    try {
      const result = await exploreConnections(collectionId, kind, ref)
      setExplored(result)
      if (!keepTrail) setTrail((t) => [...t, { kind, ref, label: result.start.label || label }].slice(-8))
    } catch (e) {
      setExploreError((e as Error).message)
    } finally {
      setExploring(false)
    }
  }

  function startExplore() {
    if (typed.trim()) return go('text', typed.trim(), typed.trim())
    const [kind, ...rest] = pick.split('::')
    if (kind === 'concept' || kind === 'doubt') return go(kind, rest.join('::'), '')
    setExploreError('Pick a concept or question, or type an idea.')
  }

  function noteList(title: string, kind: 'concept' | 'doubt', notes: ExploreNote[]) {
    return (
      <div className="explore-col">
        <h3>{title}</h3>
        {notes.length === 0 && <p className="meta">Nothing close enough.</p>}
        {notes.map((n) => (
          <div key={n.id} className="explore-note">
            <button className="link-button" onClick={() => go(kind, n.id, n.name)} title="Explore from this note">
              {n.name}
            </button>
            <span className="meta"> · {n.material} · closeness {Math.round(n.score * 100)}%</span>
            {n.linked && <span className="ok"> · already linked</span>}
            <p className="source-text">{n.excerpt}…</p>
            <a href={n.obsidian}>Open in Obsidian</a>
          </div>
        ))}
      </div>
    )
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

  function open(s: Pick<CollectionSource, 'kind' | 'book_id' | 'pdf_page' | 'start'>) {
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
        <BackLink />
      </main>
    )
  }
  if (!data) return <main className="page"><p>Loading…</p></main>

  const ready = data.members.filter((m) => m.status === 'ready')

  return (
    <main className={ideas ? 'page collection-page' : 'home collection-page'}>
      {!ideas && <h1>{data.name}</h1>}
      {error && <p className="error">{error}</p>}
      {notice && <p className="notice">{notice}</p>}

      <section className="group sources-panel" hidden={!!ideas}>
        <header>
          <h2>Sources <span className="meta">{data.members.length}</span></h2>
          <button onClick={refreshNotes} title="Writes the collection note and shared-concept notes into your Obsidian vault">
            Update Obsidian notes
          </button>
        </header>
        <AddSources collectionId={collectionId} memberIds={data.members.map((m) => m.id)} />
        <input type="search" placeholder="Search sources" aria-label="Search sources" value={sourceQuery}
          onChange={(e) => setSourceQuery(e.target.value)} />
        {data.members.length === 0 && (
          <p className="meta">Nothing here yet. In the Library, use “Add sources” above.</p>
        )}
        <ul>
          {data.members.filter((m) => m.title.toLowerCase().includes(sourceQuery.trim().toLowerCase())).map((m) => {
            const video = m.kind === 'video'
            const ready = m.status === 'ready'
            return (
              <li key={m.id} className="item">
                <span className={video ? 'icon video' : 'icon'} aria-hidden="true">{video ? '▶' : 'PDF'}</span>
                <div className="item-main">
                  {ready ? <Link to={video ? `/watch/${m.id}` : `/read/${m.id}`}>{m.title}</Link> : <strong>{m.title}</strong>}
                  <span className="meta">
                    {!ready ? m.status : video
                      ? m.duration ? `${Math.max(1, Math.round(m.duration / 60))} min` : 'video'
                      : m.pdf_pages ? `${m.pdf_pages} pages` : 'PDF'}
                  </span>
                </div>
                {ready && !video && <Link to={`/notes/${m.id}`}>Chapter notes</Link>}
              </li>
            )
          })}
        </ul>
      </section>

      <section className="explore" hidden={ideas?.view !== 'explore'}>
        <h2>Explore connections</h2>
        <p className="meta">
          Pick a concept or a question, or type an idea. You get the closest passages, concepts and questions from
          every material. Click any note to follow the trail from there.
        </p>
        <div className="row">
          <select value={pick} onChange={(e) => { setPick(e.target.value); setTyped('') }} disabled={!points}>
            <option value="">Start from…</option>
            {points && points.concepts.length > 0 && (
              <optgroup label="Concepts">
                {points.concepts.map((c) => (
                  <option key={c.id} value={`concept::${c.id}`}>{c.name} · {c.material}</option>
                ))}
              </optgroup>
            )}
            {points && points.doubts.length > 0 && (
              <optgroup label="Questions">
                {points.doubts.map((d) => (
                  <option key={d.id} value={`doubt::${d.id}`}>{d.name.slice(0, 70)} · {d.material}</option>
                ))}
              </optgroup>
            )}
          </select>
          <input
            value={typed}
            placeholder="or type an idea, e.g. oscillation"
            onChange={(e) => { setTyped(e.target.value); if (e.target.value) setPick('') }}
            onKeyDown={(e) => e.key === 'Enter' && startExplore()}
          />
          <button onClick={startExplore} disabled={exploring || (!pick && !typed.trim())}>
            {exploring ? 'Looking…' : 'Explore'}
          </button>
        </div>
        {exploreError && <p className="error">{exploreError}</p>}
        {trail.length > 1 && (
          <p className="trail meta">
            Trail:{' '}
            {trail.map((t, i) => (
              <span key={`${t.ref}-${i}`}>
                {i > 0 && ' › '}
                <button className="link-button" onClick={() => go(t.kind, t.ref, t.label, true)}>{t.label.slice(0, 40)}</button>
              </span>
            ))}
          </p>
        )}
        {explored && (
          <div className="explore-results">
            <h3>Closest to “{explored.start.label.slice(0, 80)}”</h3>
            {explored.warnings.map((w) => <p key={w} className="warn">⚠ {w}</p>)}
            <h3>Passages in your materials</h3>
            {explored.passages.length === 0 && <p className="meta">No passages found.</p>}
            {[...new Set(explored.passages.map((p) => p.book_id))].map((bookId) => {
              const group = explored.passages.filter((p) => p.book_id === bookId)
              return (
                <div key={bookId} className="explore-group">
                  <strong>{group[0].kind === 'video' ? '▶ ' : ''}{group[0].book_title}</strong>
                  {group.map((p) => (
                    <div key={`${p.pdf_page}-${p.text.slice(0, 20)}`} className="explore-note">
                      <span className="meta">{p.kind === 'video' ? `at ${p.label}` : `p. ${p.label}`} </span>
                      <button onClick={() => open(p)}>{p.kind === 'video' ? 'Watch here' : 'Go to page'}</button>
                      <p className="source-text">{p.text}</p>
                    </div>
                  ))}
                </div>
              )
            })}
            <div className="explore-cols">
              {noteList('Concept notes', 'concept', explored.concepts)}
              {noteList('Related questions', 'doubt', explored.doubts)}
            </div>
          </div>
        )}
      </section>

      <div hidden={ideas?.view !== 'map'}>
        <ConceptMap key={collectionId} collectionId={collectionId} concepts={points?.concepts ?? []} />
      </div>

      <section className="bridges" hidden={ideas?.view !== 'bridges'}>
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

      <section className="collection-chat" hidden={!!ideas}>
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
