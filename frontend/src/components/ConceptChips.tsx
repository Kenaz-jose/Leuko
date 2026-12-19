import { useState } from 'react'
import { type Concept, getConcept, saveConcept } from '../api/client'

const short = (c = '') => (/^ch(\d+)/.exec(c) ? `Ch ${Number(/^ch(\d+)/.exec(c)![1])}` : c)

export default function ConceptChips({ bookId, names }: { bookId: string; names: string[] }) {
  const [name, setName] = useState('')
  const [data, setData] = useState<Concept | null>(null)
  const [words, setWords] = useState('')
  const [linkTo, setLinkTo] = useState('')
  const [why, setWhy] = useState('')
  const [status, setStatus] = useState('')

  async function open(next: string) {
    setName(next === name ? '' : next)
    setData(null)
    setStatus('')
    if (next === name) return
    try {
      const found = await getConcept(bookId, next)
      setData(found)
      setWords(found.words)
      setLinkTo('')
      setWhy('')
    } catch (e) {
      setStatus((e as Error).message)
    }
  }

  async function save() {
    setStatus('Saving…')
    try {
      setData(await saveConcept(bookId, name, words, linkTo, why))
      setLinkTo('')
      setWhy('')
      setStatus('Saved to your vault.')
    } catch (e) {
      setStatus((e as Error).message)
    }
  }

  return (
    <div>
      <p className="terms">
        <span className="meta">Worth keeping?</span>
        {names.map((n) => (
          <button key={n} className="chip" aria-expanded={n === name} onClick={() => open(n)}>{n}</button>
        ))}
      </p>
      {name && data && (
        <div className="guess-box">
          <label>
            Explain “{name}” in your own words
            <textarea rows={4} value={words} onChange={(e) => setWords(e.target.value)} />
          </label>
          {data.others.length > 0 && (
            <label>
              Link it to
              <select value={linkTo} onChange={(e) => setLinkTo(e.target.value)}>
                <option value="">No new link</option>
                {data.others.map((o) => <option key={o} value={o}>{o} ({short(data.chapters[o])})</option>)}
              </select>
            </label>
          )}
          {data.suggested.length > 0 && !linkTo && (
            <p className="terms">
              <span className="meta">May connect to</span>
              {data.suggested.map((o) => (
                <button key={o} className="chip" onClick={() => setLinkTo(o)}>{o} · {short(data.chapters[o])}</button>
              ))}
            </p>
          )}
          {linkTo && (
            <label>
              Why are they connected?
              <textarea rows={2} maxLength={300} value={why} onChange={(e) => setWhy(e.target.value)} />
            </label>
          )}
          <button onClick={save} disabled={status === 'Saving…' || words.trim().length < 10 || (!!linkTo && why.trim().length < 5)}>Save</button>
          {data.question && <p className="feedback">{data.question}</p>}
        </div>
      )}
      {status && <p className="meta">{status}</p>}
    </div>
  )
}
