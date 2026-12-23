import { useState } from 'react'
import { type MapNode, type MapResult, type StartingPoint, explainLink, getConceptMap, linkFeedback } from '../api/client'
import MathText from './MathText'
import './conceptMap.css'

function Explain({ collectionId, a, b }: { collectionId: string; a: string; b: string }) {
  const [text, setText] = useState('')
  const [question, setQuestion] = useState('')
  const [answer, setAnswer] = useState('')
  const [feedback, setFeedback] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function run() {
    setBusy(true)
    setError('')
    try {
      const r = await explainLink(collectionId, a, b)
      setText(r.explanation)
      setQuestion(r.question)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function check() {
    setBusy(true)
    setError('')
    try {
      setFeedback((await linkFeedback(collectionId, text, question, answer.trim())).feedback)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  if (text) return (
    <>
      <MathText text={text} />
      {question && (
        <div className="cmap-try">
          <h4>Your turn</h4>
          <MathText text={question} />
          <textarea rows={3} maxLength={2000} value={answer} aria-label="Your answer" placeholder="Write what you think happens, and why"
            onChange={(e) => setAnswer(e.target.value)} />
          <button onClick={check} disabled={busy || !answer.trim()}>{busy ? 'Reading your answer…' : 'Check my thinking'}</button>
          {error && <p className="error">{error}</p>}
          {feedback && <MathText text={feedback} />}
        </div>
      )}
    </>
  )
  return (
    <p>
      <button onClick={run} disabled={busy}>{busy ? 'Explaining… this can take a few minutes' : 'Explain this connection'}</button>
      {error && <span className="error"> {error}</span>}
    </p>
  )
}

const WHY = { center: '', linked: 'Linked in your notes', same_name: 'Same name, other material', similar: 'Similar idea' }

export default function ConceptMap({ collectionId, concepts }: { collectionId: string; concepts: StartingPoint[] }) {
  const [map, setMap] = useState<MapResult | null>(null)
  const [history, setHistory] = useState<string[]>([])
  const [from, setFrom] = useState<{ a: MapNode; b: MapNode } | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function show(id: string, nextHistory: string[], link: { a: MapNode; b: MapNode } | null = null) {
    if (!id) return
    setBusy(true)
    setError(null)
    try {
      setMap(await getConceptMap(collectionId, id))
      setHistory(nextHistory)
      setFrom(link)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const spot = (i: number, total: number) => {
    const angle = (2 * Math.PI * i) / total - Math.PI / 2
    return { x: 50 + 38 * Math.cos(angle), y: 50 + 40 * Math.sin(angle) }
  }

  const card = (n: MapNode) => (
    <>
      <strong>{n.name}</strong>
      <span>{n.kind === 'doubt' ? 'Your question' : n.material}</span>
    </>
  )

  return (
    <section className="cmap">
      <h2>Concept map</h2>
      <div className="cmap-bar">
        <select value="" onChange={(e) => show(e.target.value, [])} disabled={busy || !concepts.length}>
          <option value="">{concepts.length ? 'Choose an idea for the center' : 'Write a concept note first'}</option>
          {concepts.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.material})</option>)}
        </select>
        {history.length > 0 && (
          <button disabled={busy} onClick={() => show(history[history.length - 1], history.slice(0, -1))}>Back</button>
        )}
        {busy && <span className="meta">Drawing the map…</span>}
      </div>
      {error && <p className="error">{error}</p>}
      {map && (
        <>
          {from && (
            <div className="cmap-why" role="status">
              <h3>Why “{from.a.name}” connects to “{from.b.name}”</h3>
              {from.b.evidence?.length ? (
                from.b.evidence.map((e, i) => <p key={i}>In your note “{e.note}”: <q>{e.line}</q></p>)
              ) : (
                <>
                  <p>No link in your notes. Leuko found their wording similar, so compare them and decide.</p>
                  <p><strong>{from.a.name}:</strong> {from.a.excerpt}</p>
                  <p><strong>{from.b.name}:</strong> {from.b.excerpt}</p>
                </>
              )}
              <Explain key={`${from.a.id}|${from.b.id}`} collectionId={collectionId} a={from.a.id} b={from.b.id} />
            </div>
          )}
          <div className="cmap-canvas">
            <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
              {map.neighbours.map((n, i) => {
                const p = spot(i, map.neighbours.length)
                return <line key={n.id} x1="50" y1="50" x2={p.x} y2={p.y} className={n.why} />
              })}
            </svg>
            <div className="cmap-node center">{card(map.center)}</div>
            {map.neighbours.map((n, i) => {
              const p = spot(i, map.neighbours.length)
              return (
                <button key={n.id} className={`cmap-node ${n.kind}`} style={{ left: `${p.x}%`, top: `${p.y}%` }}
                  disabled={busy} title={n.excerpt} onClick={() => show(n.id, [...history, map.center.id], { a: map.center, b: n })}>
                  {card(n)}
                  <em>{WHY[n.why]}</em>
                </button>
              )
            })}
          </div>
          {map.neighbours.length === 0 && <p className="meta">Nothing is close to this idea yet. Link it to another note or add more notes.</p>}
          <p>{map.center.excerpt} <a href={map.center.obsidian}>Open in Obsidian</a></p>
          <p className="meta">Solid lines are links in your notes. Dashed lines are suggestions. Select an idea to move it to the center.</p>
        </>
      )}
    </section>
  )
}
