// Chapter notes: kept in its own file so it never collides with client.ts.

export interface Job {
  state: 'running' | 'done' | 'error'
  done: number
  total: number
  label: string
  error: string | null
}

export interface ChapterInfo {
  name: string
  title: string
  start: number
  end: number
  generated_at: string | null
  counts: { doubts: number; concepts: number; highlights: number }
  job: Job | null
}

export interface NotesConcept {
  term: string
  definition: string
  quote: string
  pdf_page: number
  printed_page: string
  verified: boolean
}

export interface NotesDoubt {
  question: string
  answer: string
  quote: string
  pdf_page: number
  printed_page: string
}

export interface ChapterNotesData {
  chapter: string
  title: string
  model: string
  generated_at: string
  summary: string
  sections: { title: string; start: number; end: number; printed_start: string; printed_end: string; summary: string }[]
  concepts: NotesConcept[]
  doubts: NotesDoubt[]
  own_doubts: { question: string; pdf_page: number | null; printed_page: string | null; note: string }[]
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response
  try {
    res = await fetch(`/api${path}`, init)
  } catch {
    throw new Error('Cannot reach the backend. Is it running on port 8000?')
  }
  if (!res.ok) {
    let message = `Request failed (${res.status})`
    try {
      const body = await res.json()
      if (typeof body.message === 'string') message = body.message
      else if (typeof body.detail === 'string') message = body.detail
    } catch {
      // the error body was not JSON
    }
    throw new Error(message)
  }
  return res.json() as Promise<T>
}

export const listChapters = (bookId: string) => call<ChapterInfo[]>(`/books/${bookId}/chapters`)

export const startChapterNotes = (bookId: string, chapter: string, force = false) =>
  call<Job>(`/books/${bookId}/chapters/${chapter}/notes`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ force }),
  })

export async function getChapterNotes(bookId: string, chapter: string): Promise<ChapterNotesData | null> {
  try {
    const r = await call<{ notes: ChapterNotesData | null }>(`/books/${bookId}/chapters/${chapter}/notes`)
    return r.notes
  } catch (e) {
    if ((e as Error).message.startsWith('No notes')) return null   // nothing generated yet
    throw e
  }
}
