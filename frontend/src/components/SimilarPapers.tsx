import { useState } from 'react'

interface Paper { id?: string; title: string; url: string; year: string; authors: string[]; summary: string; score: number | null; why: string; shared: number }

async function call<T>(path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api/research/${path}`, body === undefined ? undefined : {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
  if (!res.ok) {
    const e = await res.json().catch(() => ({}))
    throw new Error(e.message || (typeof e.detail === 'string' ? e.detail : 'Check that the title and a full abstract are filled in.'))
  }
  return res.json()
}

export default function SimilarPapers() {
  const [query, setQuery] = useState('')
  const [choices, setChoices] = useState<Paper[]>([])
  const [seed, setSeed] = useState({ id: '', title: '', summary: '' })
  const [motive, setMotive] = useState('')
  const [marks, setMarks] = useState<Record<string, boolean>>({}) // title -> relevant or not
  const [searches, setSearches] = useState('')
  const [found, setFound] = useState<{ papers: Paper[]; warnings: string[]; note: string; log: string[]; refs: number }>()
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')

  async function attempt(label: string, work: () => Promise<void>) {
    setBusy(label)
    setError('')
    try { await work() } catch (e) { setError((e as Error).message) }
    setBusy('')
  }

  const pick = (next: typeof seed) => { setSeed(next); setMotive(''); setMarks({}); setFound(undefined) }
  const lines = searches.split('\n').map((l) => l.trim()).filter(Boolean).slice(0, 5)

  const run = () => attempt('Collecting and scoring papers…', async () => {
    const all = found?.papers ?? []
    setFound(await call('similar', {
      seed, motive, searches: lines,
      liked: all.filter((p) => marks[p.title] === true && p.id).map((p) => p.id),
      rejected: Object.keys(marks).filter((t) => !marks[t]),
    }))
  })

  const good = (found?.papers ?? []).filter((p) => p.score === null || p.score >= 6 || (p.score >= 4 && p.shared >= 3))
  const shown = good.filter((p) => marks[p.title] !== false).slice(0, 10)

  return (
    <section>
      <h2>Find papers like this one</h2>
      <p><input style={{ width: '75%' }} aria-label="Paper title or DOI" placeholder="Paper title or DOI" value={query} onChange={(e) => setQuery(e.target.value)} />{' '}
        <button disabled={!!busy || query.trim().length < 5} onClick={() => attempt('Looking for the paper…', async () => {
          const list = await call<Paper[]>(`paper?q=${encodeURIComponent(query)}`)
          setChoices(list)
          if (!list.length) { pick({ id: '', title: query, summary: '' }); setError('Not found. Paste the abstract below.') }
        })}>Look up</button></p>
      {choices.map((c) => (
        <p key={c.url}><button onClick={() => { pick({ id: c.id ?? '', title: c.title, summary: c.summary }); setChoices([]) }}>This one</button> {c.title} <span className="meta">{c.authors.join(', ')} · {c.year}</span></p>
      ))}
      <input style={{ width: '100%' }} aria-label="Title of your paper" placeholder="Title" value={seed.title} onChange={(e) => pick({ ...seed, id: '', title: e.target.value })} />
      <textarea rows={5} style={{ width: '100%' }} aria-label="Abstract of your paper" placeholder="Abstract (filled by Look up, or paste it)" value={seed.summary} onChange={(e) => pick({ ...seed, summary: e.target.value })} />
      <p><button disabled={!!busy || seed.title.length < 5 || seed.summary.length < 100} onClick={() => attempt('Reading your abstract…', async () => {
        const a = await call<{ motive: string; searches: string[] }>('analyze', seed)
        setMotive(a.motive)
        setMarks({})
        setFound(undefined)
        setSearches(a.searches.join('\n'))
      })}>Analyze paper</button></p>

      {motive && (
        <>
          <p className="meta">The paper’s motive, as the model reads it. Edit it until it says what you mean.</p>
          <textarea rows={2} style={{ width: '100%' }} aria-label="Motive" value={motive} onChange={(e) => setMotive(e.target.value)} />
          <details><summary>Searches</summary><textarea rows={4} style={{ width: '100%' }} aria-label="Searches" value={searches} onChange={(e) => setSearches(e.target.value)} /></details>
          <p><button disabled={!!busy || motive.trim().length < 15 || !lines.length} onClick={run}>Find similar papers</button></p>
        </>
      )}
      {busy && <p role="status">{busy}</p>}
      {error && <p role="alert">{error}</p>}
      {found && (
        <>
          {found.warnings.map((w) => <p key={w} role="alert">{w}</p>)}
          <p className="meta">Scored {found.papers.length} papers; showing the best {shown.length}. {found.refs ? `${found.refs} references of your paper were used.` : 'No reference list was available for your paper (select it with Look up).'}</p>
          {!shown.length && <p>No paper scored high enough. Make the motive less narrow, or add searches.</p>}
          {shown.map((p) => (
            <div key={p.url} style={{ marginBottom: 14 }}>
              <strong>{p.score === null ? 'Not scored' : `${p.score}/10`}</strong> <a href={p.url} target="_blank" rel="noreferrer">{p.title}</a> <span className="meta">{p.authors.join(', ')} · {p.year}</span>
              <div className="meta">{p.why}{p.shared > 0 && ` · shares ${p.shared} references with your paper`}</div>
              {p.summary && <details><summary>Abstract</summary><p>{p.summary}</p></details>}
              <button aria-pressed={marks[p.title] === true} onClick={() => setMarks({ ...marks, [p.title]: true })}>Relevant</button>{' '}
              <button onClick={() => setMarks({ ...marks, [p.title]: false })}>Not relevant</button>
            </div>
          ))}
          {Object.keys(marks).length > 0 && <p><button disabled={!!busy} onClick={run}>Search again using my marks</button></p>}
          <details><summary>Debug log</summary><pre style={{ whiteSpace: 'pre-wrap' }}>{found.log.join('\n')}</pre></details>
          <p className="meta">Scored from titles and abstracts only. Saved in your vault: {found.note}</p>
        </>
      )}
    </section>
  )
}
