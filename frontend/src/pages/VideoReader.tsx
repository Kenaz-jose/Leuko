import { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import { type Book, type Transcript, getBook, getTranscript } from '../api/client'
import ChatPanel from '../components/ChatPanel'
import '../video.css'

/* ---------- YouTube IFrame Player API (loaded once) ---------- */

interface YTPlayer {
  seekTo(seconds: number, allowSeekAhead: boolean): void
  playVideo(): void
  getCurrentTime(): number
  destroy(): void
}
interface YTNamespace {
  Player: new (el: HTMLElement, opts: Record<string, unknown>) => YTPlayer
}
declare global {
  interface Window {
    YT?: YTNamespace
    onYouTubeIframeAPIReady?: () => void
  }
}

let apiPromise: Promise<YTNamespace> | null = null
function loadYouTubeApi(): Promise<YTNamespace> {
  if (window.YT?.Player) return Promise.resolve(window.YT)
  if (!apiPromise) {
    apiPromise = new Promise((resolve, reject) => {
      const previous = window.onYouTubeIframeAPIReady
      window.onYouTubeIframeAPIReady = () => {
        previous?.()
        if (window.YT) resolve(window.YT)
      }
      const script = document.createElement('script')
      script.src = 'https://www.youtube.com/iframe_api'
      script.onerror = () => {
        apiPromise = null
        reject(new Error('Could not load the YouTube player. Check your internet connection.'))
      }
      document.head.appendChild(script)
    })
  }
  return apiPromise
}

/* ---------- helpers ---------- */

const fmt = (s: number) => {
  const t = Math.floor(s)
  const h = Math.floor(t / 3600)
  const m = Math.floor((t % 3600) / 60)
  const sec = t % 60
  return h ? `${h}:${String(m).padStart(2, '0')}:${String(sec).padStart(2, '0')}` : `${m}:${String(sec).padStart(2, '0')}`
}

interface Line {
  seg: number // index into segments
  start: number
  text: string
  id: number // position in the flat list
}

/** Index of the last line that starts at or before `t` (-1 before the first line). */
function lineAt(starts: number[], t: number): number {
  let lo = 0
  let hi = starts.length - 1
  let found = -1
  while (lo <= hi) {
    const mid = (lo + hi) >> 1
    if (starts[mid] <= t) {
      found = mid
      lo = mid + 1
    } else hi = mid - 1
  }
  return found
}

const TranscriptLine = memo(function TranscriptLine(props: {
  line: Line
  active: boolean
  onSeek: (s: number) => void
}) {
  const { line, active, onSeek } = props
  return (
    <>
      <span
        id={`line-${line.id}`}
        className={active ? 't-line active' : 't-line'}
        onClick={() => onSeek(line.start)}
        title={`Jump to ${fmt(line.start)}`}
      >
        {line.text}
      </span>{' '}
    </>
  )
})

/* ---------- page ---------- */

export default function VideoReader() {
  const { bookId = '' } = useParams()
  const [params] = useSearchParams()
  const startAt = Number(params.get('t')) || 0 // links from a collection answer open at that second
  const [book, setBook] = useState<Book | null>(null)
  const [transcript, setTranscript] = useState<Transcript | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [playerError, setPlayerError] = useState<string | null>(null)
  const [activeLine, setActiveLine] = useState(-1)
  const [follow, setFollow] = useState(true)
  const [tab, setTab] = useState<'doubts' | 'chapters'>('doubts')

  const mountRef = useRef<HTMLDivElement>(null)
  const playerRef = useRef<YTPlayer | null>(null)
  const boxRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    getBook(bookId)
      .then(async (b) => {
        setBook(b)
        if (b.status === 'ready') setTranscript(await getTranscript(bookId))
      })
      .catch((e: Error) => setError(e.message))
  }, [bookId])

  // Older transcripts have no per-line cues: fall back to one line per segment.
  const lines = useMemo<Line[]>(() => {
    if (!transcript) return []
    const out: Line[] = []
    transcript.segments.forEach((seg, si) => {
      const cues = seg.cues?.length ? seg.cues : [{ start: seg.start, end: seg.end, text: seg.text }]
      cues.forEach((c) => out.push({ seg: si, start: c.start, text: c.text, id: out.length }))
    })
    return out
  }, [transcript])
  const starts = useMemo(() => lines.map((l) => l.start), [lines])
  const bySegment = useMemo(() => {
    const groups: Line[][] = transcript ? transcript.segments.map(() => []) : []
    lines.forEach((l) => groups[l.seg].push(l))
    return groups
  }, [lines, transcript])

  // Create the YouTube player once the video id is known.
  useEffect(() => {
    const videoId = transcript?.video_id
    const host = mountRef.current
    if (!videoId || !host) return
    let cancelled = false
    const slot = document.createElement('div')
    host.appendChild(slot)
    loadYouTubeApi()
      .then((YT) => {
        if (cancelled) return
        playerRef.current = new YT.Player(slot, {
          videoId,
          playerVars: { cc_load_policy: 1, rel: 0, playsinline: 1, origin: window.location.origin },
          events: {
            onReady: (e: { target: YTPlayer }) => {
              if (startAt > 0) e.target.seekTo(startAt, true)
            },
            onError: (e: { data: number }) =>
              setPlayerError(
                e.data === 101 || e.data === 150
                  ? 'The owner of this video does not allow it to play here.'
                  : 'This video cannot be played (it may be private or removed).',
              ),
          },
        })
      })
      .catch((e: Error) => setPlayerError(e.message))
    return () => {
      cancelled = true
      // the YouTube player only gets its methods once it is ready, so leaving early has nothing to destroy
      const p = playerRef.current
      if (p && typeof p.destroy === 'function') {
        try {
          p.destroy()
        } catch {
          // the iframe is already gone
        }
      }
      playerRef.current = null
      slot.remove()
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [transcript?.video_id])

  // Follow the video: ask the player for its time 4 times a second, re-render only when the line changes.
  useEffect(() => {
    if (!starts.length) return
    const timer = setInterval(() => {
      const p = playerRef.current
      if (!p || typeof p.getCurrentTime !== 'function') return
      const i = lineAt(starts, p.getCurrentTime())
      setActiveLine((prev) => (prev === i ? prev : i))
    }, 250)
    return () => clearInterval(timer)
  }, [starts])

  // Keep the spoken line in the middle of the transcript box.
  useEffect(() => {
    const box = boxRef.current
    const el = document.getElementById(`line-${activeLine}`)
    if (!follow || !box || !el) return
    const top = el.offsetTop - box.clientHeight / 2
    box.scrollTo({ top: Math.max(0, top), behavior: 'smooth' })
  }, [activeLine, follow])

  const seek = useCallback(
    (seconds: number) => {
      const p = playerRef.current
      if (!p) return
      p.seekTo(seconds, true)
      p.playVideo()
      setFollow(true)
      setActiveLine(lineAt(starts, seconds))
    },
    [starts],
  )

  if (error) {
    return (
      <main className="page">
        <p className="error">{error}</p>
        <Link to="/">← Library</Link>
      </main>
    )
  }
  if (!book) return <main className="page"><p>Loading…</p></main>
  if (book.status !== 'ready') {
    return (
      <main className="page">
        <p>This video is still being prepared (status: {book.status}).</p>
        {book.error && <p className="error">{book.error}</p>}
        <Link to="/">← Library</Link>
      </main>
    )
  }
  if (!transcript) return <main className="page"><p>Loading transcript…</p></main>

  const activeSeg = transcript.segments[lines[activeLine]?.seg ?? 0]
  const currentChapter = transcript.chapters.find(
    (c) => activeSeg && c.first_segment <= activeSeg.n && activeSeg.n <= c.last_segment,
  )
  const youtubeUrl = `https://www.youtube.com/watch?v=${transcript.video_id}`

  return (
    <div className="reader video-reader">
      <header className="reader-bar">
        <Link to="/">← Library</Link>
        <strong className="reader-title">{book.title}</strong>
        <a href={youtubeUrl} target="_blank" rel="noreferrer">Open on YouTube</a>
      </header>

      <div className="reader-body">
        <div className="video-pane">
          <div className="player-wrap" ref={mountRef} />
          {playerError && (
            <p className="player-error error">
              {playerError} <a href={youtubeUrl} target="_blank" rel="noreferrer">Watch on YouTube</a> — the transcript below still works.
            </p>
          )}
          <div className="transcript-bar">
            <span className="grow meta">
              {transcript.source === 'subtitle-file'
                ? 'Transcript from your subtitle file'
                : transcript.generated
                  ? 'Auto-generated captions'
                  : 'Captions by the uploader'}
              {currentChapter ? ` · ${currentChapter.title}` : ''}
            </span>
            {!follow && <button onClick={() => setFollow(true)}>Follow video</button>}
          </div>
          {transcript.generated && (
            <p className="t-note">
              Auto-captions can mishear words, and a spoken transcript has no equations. Check important
              answers at the timestamp they cite.
            </p>
          )}
          <div
            className="transcript"
            ref={boxRef}
            onWheel={() => setFollow(false)}
            onTouchMove={() => setFollow(false)}
          >
            {transcript.segments.map((seg, si) => (
              <div key={seg.n}>
                <button className="t-seg-head" onClick={() => seek(seg.start)}>
                  ▶ {seg.label}
                </button>
                <p style={{ margin: 0 }}>
                  {bySegment[si].map((l) => (
                    <TranscriptLine key={l.id} line={l} active={l.id === activeLine} onSeek={seek} />
                  ))}
                </p>
              </div>
            ))}
          </div>
        </div>

        <aside className="side-pane">
          <div className="tabs" role="tablist">
            <button role="tab" aria-selected={tab === 'doubts'} onClick={() => setTab('doubts')}>Doubts</button>
            <button role="tab" aria-selected={tab === 'chapters'} onClick={() => setTab('chapters')}>Chapters</button>
          </div>
          <div className="tab-body" hidden={tab !== 'doubts'}>
            <ChatPanel
              bookId={bookId}
              page={activeSeg?.n ?? 1}
              onGoToPage={(p) => {
                const seg = transcript.segments[p - 1]
                if (seg) seek(seg.start)
              }}
            />
          </div>
          <div className="tab-body" hidden={tab !== 'chapters'}>
            <ul className="chapter-list">
              {transcript.chapters.map((c) => (
                <li key={c.start}>
                  <button className={c === currentChapter ? 'current' : ''} onClick={() => seek(c.start)}>
                    <span className="ts">{fmt(c.start)}</span>
                    <span>{c.title}</span>
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </aside>
      </div>
    </div>
  )
}