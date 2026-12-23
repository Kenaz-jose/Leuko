import { Link } from 'react-router-dom'
import BackLink from '../components/BackLink'
import { useCallback, useEffect, useState } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'
import { getBook } from '../api/client'
import {
  type ChapterInfo,
  type ChapterNotesData,
  getChapterNotes,
  listChapters,
  startChapterNotes,
} from '../api/chapterNotes'
import MathText from '../components/MathText'

type Tab = 'summary' | 'concepts' | 'doubts'

const pageLabel = (printed: string, pdf: number) => `p. ${printed || `pdf ${pdf}`}`

function when(iso: string | null) {
  return iso ? new Date(iso).toLocaleString() : ''
}

export default function ChapterNotes() {
  const { bookId = '' } = useParams()
  const [params, setParams] = useSearchParams()
  const [title, setTitle] = useState('')
  const [chapters, setChapters] = useState<ChapterInfo[] | null>(null)
  const [notes, setNotes] = useState<ChapterNotesData | null>(null)
  const [tab, setTab] = useState<Tab>('summary')
  const [error, setError] = useState<string | null>(null)

  const selected = params.get('chapter') ?? chapters?.[0]?.name ?? ''
  const current = chapters?.find((c) => c.name === selected) ?? null
  const running = chapters?.some((c) => c.job?.state === 'running') ?? false

  const refresh = useCallback(async () => {
    try {
      setChapters(await listChapters(bookId))
      setError(null)
    } catch (e) {
      setError((e as Error).message)
    }
  }, [bookId])

  useEffect(() => {
    getBook(bookId).then((b) => setTitle(b.title)).catch(() => undefined)
    refresh()
  }, [bookId, refresh])

  // while a chapter is being generated, check on it every 2 seconds
  useEffect(() => {
    if (!running) return
    const timer = setInterval(refresh, 2000)
    return () => clearInterval(timer)
  }, [running, refresh])

  // load the saved notes when the chapter changes or a job finishes
  const finishedAt = current?.generated_at ?? null
  useEffect(() => {
    if (!selected || !finishedAt) {
      setNotes(null)
      return
    }
    getChapterNotes(bookId, selected)
      .then(setNotes)
      .catch((e: Error) => setError(e.message))
  }, [bookId, selected, finishedAt])

  async function generate(force: boolean) {
    if (force && !window.confirm('Start over? Every saved piece of progress for this chapter is discarded and the model is asked again.')) return
    setError(null)
    try {
      await startChapterNotes(bookId, selected, force)
      await refresh()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const job = current?.job ?? null

  return (
    <main className="page">
      <p className="notes-back"><Link className="back-link" to={`/read/${bookId}`}>← Back to study</Link> <BackLink /></p>
      <h1>Chapter notes</h1>
      {title && <p className="meta">{title}</p>}
      {error && <p className="error">{error}</p>}
      {chapters === null && !error && <p>Loading chapters…</p>}
      {chapters?.length === 0 && <p>No chapters were found in this book.</p>}

      {chapters && chapters.length > 0 && (
        <div className="notes-layout">
          <nav className="chapter-list" aria-label="Chapters">
            <ul>
              {chapters.map((c) => (
                <li key={c.name}>
                  <button
                    className={`chapter-item${c.name === selected ? ' active' : ''}`}
                    onClick={() => setParams({ chapter: c.name })}
                  >
                    {c.title}
                    <small>
                      {c.job?.state === 'running'
                        ? 'Generating…'
                        : c.generated_at
                          ? 'Notes ready'
                          : 'Not generated yet'}
                      {' · '}{c.counts.doubts} doubts · {c.counts.concepts} concepts
                    </small>
                  </button>
                </li>
              ))}
            </ul>
          </nav>

          <section>
            {current && (
              <>
                <h2>{current.title}</h2>

                {job?.state === 'running' && (
                  <div className="progress-row">
                    <progress value={job.done} max={job.total} />
                    <span className="meta">{job.label}</span>
                  </div>
                )}
                {job?.state === 'error' && <p className="error">{job.error}</p>}

                <div className="row">
                  <button onClick={() => generate(false)} disabled={job?.state === 'running'}>
                    {current.generated_at ? 'Refresh notes' : 'Generate notes'}
                  </button>
                  {current.generated_at && (
                    <button onClick={() => generate(true)} disabled={job?.state === 'running'}>
                      Start over
                    </button>
                  )}
                </div>
                {!current.generated_at && job?.state !== 'running' && (
                  <p className="meta">
                    A chapter takes a while on a local model. It keeps working in the background, and if it stops,
                    running it again continues from where it stopped.
                  </p>
                )}

                {notes && (
                  <>
                    <p className="meta-line">
                      Generated {when(notes.generated_at)} by {notes.model}. Saved in your vault under this chapter's
                      notes folder, so you can open and edit it in Obsidian.
                    </p>
                    <div className="tabs" role="tablist">
                      {(['summary', 'concepts', 'doubts'] as Tab[]).map((t) => (
                        <button
                          key={t}
                          role="tab"
                          className={`tab${tab === t ? ' active' : ''}`}
                          onClick={() => setTab(t)}
                        >
                          {t === 'summary' ? 'Summary' : t === 'concepts' ? 'Key concepts' : 'Doubts'}
                        </button>
                      ))}
                    </div>

                    {tab === 'summary' && (
                      <>
                        <MathText text={notes.summary} />
                        {notes.sections.map((s) => (
                          <div className="note-card" key={s.title}>
                            <h3>
                              {s.title}{' '}
                              <span className="meta">
                                (p. {s.printed_start === s.printed_end ? s.printed_start : `${s.printed_start}–${s.printed_end}`})
                              </span>
                            </h3>
                            <MathText text={s.summary} />
                          </div>
                        ))}
                      </>
                    )}

                    {tab === 'concepts' && (
                      <>
                        <p className="meta">
                          Make each concept your own: write it in your words from the reader, and it joins your graph.
                        </p>
                        {notes.concepts.length === 0 && <p>No concepts could be checked against the text.</p>}
                        {notes.concepts.map((c) => (
                          <div className="note-card" key={c.term}>
                            <h3>
                              {c.term} <span className="meta">({pageLabel(c.printed_page, c.pdf_page)})</span>
                            </h3>
                            <MathText text={c.definition} />
                            {c.quote ? (
                              <blockquote>{c.quote}</blockquote>
                            ) : (
                              <p className="warn">No sentence in the book matched this definition. Check it on the page.</p>
                            )}
                          </div>
                        ))}
                      </>
                    )}

                    {tab === 'doubts' && (
                      <>
                        <h3>Likely doubts, answered from the text</h3>
                        {notes.doubts.length === 0 && <p>No doubts could be checked against the text.</p>}
                        {notes.doubts.map((d) => (
                          <div className="note-card" key={d.question}>
                            <h3>{d.question}</h3>
                            <MathText text={d.answer} />
                            <blockquote>{d.quote}</blockquote>
                            <span className="meta">{pageLabel(d.printed_page, d.pdf_page)}</span>
                          </div>
                        ))}
                        <h3>Your doubts in this chapter</h3>
                        {notes.own_doubts.length === 0 && <p className="meta">You have not asked a doubt in this chapter yet.</p>}
                        <ul>
                          {notes.own_doubts.map((d) => (
                            <li key={d.note}>
                              {d.question}
                              {d.pdf_page ? <span className="meta"> ({pageLabel(d.printed_page ?? '', d.pdf_page)})</span> : null}
                            </li>
                          ))}
                        </ul>
                      </>
                    )}
                  </>
                )}
              </>
            )}
          </section>
        </div>
      )}
    </main>
  )
}
