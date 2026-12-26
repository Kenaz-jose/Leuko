import { useEffect, useState, type ReactNode } from 'react'
import MathText from '../components/MathText'
import './research.css'
import PaperReport, { type Report } from '../components/PaperReport'

interface Paper { key?: string; id?: string; title: string; url: string; year?: string; authors?: string[]; summary: string; score?: number | null; why?: string; shared?: number; report?: Report }
interface Collection { id: string; name: string; papers: Paper[] }

async function call<T>(path: string, body?: unknown, method?: string): Promise<T> {
  const form = body instanceof FormData
  const res = await fetch(`/api/research/${path}`, {
    method: method ?? (body ? 'POST' : 'GET'),
    headers: body && !form ? { 'Content-Type': 'application/json' } : undefined,
    body: form ? body : body ? JSON.stringify(body) : undefined,
  })
  if (!res.ok) {
    const e = await res.json().catch(() => ({}))
    throw new Error(e.message || (typeof e.detail === 'string' ? e.detail : 'Something went wrong. Please try again.'))
  }
  return res.json()
}

function Item({ p, children }: { p: Paper; children: ReactNode }) {
  return (
    <article className="paper">
      {p.score != null && <span className="score">{p.score}/10</span>}
      {p.url ? <a href={p.url} target="_blank" rel="noreferrer">{p.title}</a> : <strong>{p.title}</strong>}
      <p className="meta">{[p.authors?.join(', '), p.year].filter(Boolean).join(' · ')}</p>
      {p.why && <p>{p.why}</p>}
      {p.summary && <details><summary>{p.url ? 'Abstract' : 'Preview'}</summary><p>{p.summary}</p></details>}
      <div className="row">{children}</div>
    </article>
  )
}

export default function Research() {
  const [list, setList] = useState<{ id: string; name: string }[]>([])
  const [col, setCol] = useState<Collection>()
  const [name, setName] = useState('')
  const [tab, setTab] = useState<'find' | 'sources' | 'ask'>('find')
  const [query, setQuery] = useState('')
  const [choices, setChoices] = useState<Paper[]>([])
  const [seed, setSeed] = useState({ id: '', title: '', summary: '' })
  const [motive, setMotive] = useState('')
  const [searches, setSearches] = useState<string[]>([])
  const [papers, setPapers] = useState<Paper[]>()
  const [marks, setMarks] = useState<Record<string, boolean>>({})
  const [question, setQuestion] = useState('')
  const [answer, setAnswer] = useState<{ answer: string; left_out: number }>()
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')

  async function attempt(label: string, work: () => Promise<void>) {
    setBusy(label)
    setError('')
    try { await work() } catch (e) { setError((e as Error).message) }
    setBusy('')
  }
  const refresh = () => call<{ id: string; name: string }[]>('collections').then(setList)
  useEffect(() => { refresh().catch(() => setError('Could not load your collections.')) }, [])

  const open = (id: string) => attempt('Opening…', async () => { setCol(await call(`collections/${id}`)); setAnswer(undefined) })
  const add = (p: Paper) => attempt('Adding…', async () => setCol(await call(`collections/${col!.id}/papers`, { title: p.title, url: p.url, summary: p.summary })))

  const analyze = (next: typeof seed) => attempt('Reading the paper…', async () => {
    setSeed(next); setChoices([]); setPapers(undefined); setMarks({})
    const a = await call<{ motive: string; searches: string[] }>('analyze', next)
    setMotive(a.motive); setSearches(a.searches)
  })

  const run = () => attempt('Finding and scoring papers. This can take a few minutes…', async () => {
    const r = await call<{ papers: Paper[]; warnings: string[] }>('similar', {
      seed, motive, searches: searches.filter((s) => s.trim()),
      liked: (papers ?? []).filter((p) => marks[p.title] && p.id).map((p) => p.id),
      rejected: Object.keys(marks).filter((t) => !marks[t]),
    })
    setPapers(r.papers)
    setError(r.warnings.join(' '))
  })

  const shown = (papers ?? [])
    .filter((p) => (p.score == null || p.score >= 6 || (p.score >= 4 && (p.shared ?? 0) >= 3)) && marks[p.title] !== false)
    .slice(0, 10)

  return (
    <main className="research">
      <h1>Research</h1>
      <div className="row">
        {list.map((c) => <button key={c.id} aria-pressed={col?.id === c.id} disabled={!!busy} onClick={() => open(c.id)}>{c.name}</button>)}
        <input aria-label="New collection name" placeholder="New collection name" value={name} onChange={(e) => setName(e.target.value)} />
        <button disabled={!!busy || name.trim().length < 2} onClick={() => attempt('Creating…', async () => {
          setCol(await call('collections', { text: name })); setName(''); setAnswer(undefined); await refresh()
        })}>Create</button>
      </div>

      {!col && <p className="empty">Create or open a collection to start gathering papers.</p>}
      {busy && <p role="status" className="empty">{busy}</p>}
      {error && <p role="alert" className="empty">{error}</p>}

      {col && (
        <>
          <div className="row tabs-line">
            <button aria-pressed={tab === 'find'} onClick={() => setTab('find')}>Find papers</button>
            <button aria-pressed={tab === 'sources'} onClick={() => setTab('sources')}>Sources ({col.papers.length})</button>
            <button aria-pressed={tab === 'ask'} onClick={() => setTab('ask')}>Ask</button>
          </div>

          {tab === 'find' && (
            <>
              <section className="card">
                <label>Start from a paper</label>
                <div className="row">
                  <input className="grow" placeholder="Title or DOI" value={query} onChange={(e) => setQuery(e.target.value)} />
                  <button disabled={!!busy || query.trim().length < 5} onClick={() => attempt('Looking it up…', async () => {
                    const found = await call<Paper[]>(`paper?q=${encodeURIComponent(query)}`)
                    setChoices(found)
                    if (!found.length) setError('Not found. Paste the title and abstract below.')
                  })}>Search</button>
                </div>
                {choices.map((c) => (
                  <button key={c.url} className="choice" onClick={() => analyze({ id: c.id ?? '', title: c.title, summary: c.summary })}>{c.title} ({c.year})</button>
                ))}
                <details>
                  <summary>Paste title and abstract instead</summary>
                  <input placeholder="Title" value={seed.title} onChange={(e) => setSeed({ ...seed, id: '', title: e.target.value })} />
                  <textarea rows={5} placeholder="Abstract" value={seed.summary} onChange={(e) => setSeed({ ...seed, summary: e.target.value })} />
                  <button disabled={!!busy || seed.title.length < 5 || seed.summary.length < 100} onClick={() => analyze(seed)}>Continue</button>
                </details>
              </section>

              {motive && (
                <section className="card">
                  <label>What this paper is trying to do</label>
                  <textarea rows={3} value={motive} onChange={(e) => setMotive(e.target.value)} />
                  <details>
                    <summary>Search terms</summary>
                    <textarea rows={5} value={searches.join('\n')} onChange={(e) => setSearches(e.target.value.split('\n').slice(0, 5))} />
                  </details>
                  <button disabled={!!busy || motive.trim().length < 15 || !searches.some((s) => s.trim())} onClick={run}>Find similar papers</button>
                </section>
              )}

              {papers && !shown.length && <p className="empty">Nothing scored high enough. Try a broader description or more search terms.</p>}
              {shown.map((p) => (
                <Item key={p.url} p={p}>
                  <button disabled={!!busy || col.papers.some((x) => x.title === p.title)} onClick={() => add(p)}>{col.papers.some((x) => x.title === p.title) ? 'Added' : 'Add to collection'}</button>
                  <button aria-pressed={marks[p.title] === true} onClick={() => setMarks({ ...marks, [p.title]: true })}>Relevant</button>
                  <button onClick={() => setMarks({ ...marks, [p.title]: false })}>Not relevant</button>
                </Item>
              ))}
              {Object.keys(marks).length > 0 && <button disabled={!!busy} onClick={run}>Search again using my marks</button>}
            </>
          )}

          {tab === 'sources' && (
            <>
              <section className="card">
                <label htmlFor="pdf">Upload your own papers (PDF)</label>
                <input id="pdf" type="file" accept="application/pdf" multiple disabled={!!busy} onChange={(e) => {
                  const input = e.target
                  const files = [...(input.files ?? [])]
                  attempt('Reading your PDFs…', async () => {
                    for (const file of files) {
                      const data = new FormData()
                      data.append('file', file)
                      setCol(await call(`collections/${col.id}/upload`, data))
                    }
                    input.value = ''
                  })
                }} />
              </section>
              {!col.papers.length && <p className="empty">No sources yet. Upload a PDF or add papers from Find papers.</p>}
              {col.papers.map((p) => (
                <Item key={p.key} p={p}>
                  <button disabled={!!busy} onClick={() => attempt('Reading the whole paper. This can take a few minutes…', async () => setCol(await call(`collections/${col.id}/papers/${p.key}/report?redo=${!!p.report?.glance}`, undefined, 'POST')))}>{p.report?.glance ? 'Rewrite report' : p.report?.parts ? 'Finish report' : 'Make report'}</button>
                  <button disabled={!!busy} onClick={() => attempt('Removing…', async () => setCol(await call(`collections/${col.id}/papers/${p.key}`, undefined, 'DELETE')))}>Remove</button>
                  {p.report?.parts && <PaperReport report={p.report} />}
                </Item>
              ))}
            </>
          )}

          {tab === 'ask' && (
            <section className="card">
              <label>Ask across your sources</label>
              <textarea rows={3} placeholder="For example: how do these papers reach the quartet state, and what is still open?" value={question} onChange={(e) => setQuestion(e.target.value)} />
              <button disabled={!!busy || !col.papers.length || question.trim().length < 5} onClick={() => attempt('Reading your sources…', async () => setAnswer(await call(`collections/${col.id}/ask`, { text: question })))}>Ask</button>
              {answer && (
                <div>
                  <MathText text={answer.answer} />
                  {answer.left_out > 0 && <p className="meta">{answer.left_out} sources may not have been read. Ask a narrower question or use a smaller collection.</p>}
                  <ol className="meta">{col.papers.map((p) => <li key={p.key}>{p.title}</li>)}</ol>
                </div>
              )}
            </section>
          )}
        </>
      )}
    </main>
  )
}
