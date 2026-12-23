export type BookStatus = 'ingesting' | 'parsing' | 'ocr' | 'embedding' | 'ready' | 'error'

export type Shelf = 'reading' | 'completed'

export interface Book {
  id: string
  title: string
  status: BookStatus
  shelf?: Shelf
  pdf_pages?: number
  chunk_count?: number
  error?: string
  progress?: { done: number; total: number } | null
  duplicate?: boolean
  kind?: 'pdf' | 'video'
  video_id?: string
  duration?: number
  collection_id?: string | null
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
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

export const listBooks = () => request<Book[]>('/books')
export const getBook = (id: string) => request<Book>(`/books/${id}`)

export const setShelf = (id: string, shelf: Shelf) =>
  request<Book>(`/books/${id}/shelf`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ shelf }),
  })

export function uploadBook(file: File) {
  const form = new FormData()
  form.append('file', file)
  return request<Book>('/books', { method: 'POST', body: form })
}

export interface PageExplanation {
  pdf_page: number
  printed_page: string
  explanation: string
  summary: string
  terms: string[]
  unchecked_numbers: string[]
  section?: string[]
  key_points?: { point: string; quote: string }[]
  cached: boolean
}

export interface Source {
  number: number
  pdf_page: number
  printed_page: string
  text: string
  is_current_page: boolean
  verified: boolean
  quote: string
}

export interface RelatedDoubt {
  note: string
  question: string
  printed_page: string | null
}

export interface DoubtAnswer {
  concepts?: string[]
  feedback?: string | null
  question: string
  answer: string
  covered: boolean
  current_pdf_page: number | null
  sources: Source[]
  verified: boolean
  uncited_sentences: string[]
  note?: string | null
  related_doubts?: RelatedDoubt[]
}

export const getExplanation = (bookId: string, page: number, refresh = false) =>
  request<PageExplanation>(
    `/books/${bookId}/pages/${page}/explanation${refresh ? '?refresh=true' : ''}`,
  )

export const askDoubt = (bookId: string, question: string, pdfPage: number, guess?: string, previous?: string) =>
  request<DoubtAnswer>(`/books/${bookId}/doubts`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, pdf_page: pdfPage, guess, previous }),
  })

export interface SettingsInfo {
  provider: string
  model: string
  ollama_base_url: string
  providers: string[]
  keys: Record<string, 'keychain' | 'file' | null>
}

const jsonBody = (body: unknown): RequestInit => ({
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
})

export const getSettings = () => request<SettingsInfo>('/settings')

export const saveSettings = (provider: string, model: string, ollama_base_url: string) =>
  request<SettingsInfo>('/settings', { method: 'PUT', ...jsonBody({ provider, model, ollama_base_url }) })

export const saveKey = (provider: string, api_key: string) =>
  request<SettingsInfo>(`/settings/keys/${provider}`, { method: 'PUT', ...jsonBody({ api_key }) })

export const deleteKey = (provider: string) =>
  request<SettingsInfo>(`/settings/keys/${provider}`, { method: 'DELETE' })

export const testModel = () =>
  request<{ ok: boolean; model: string; seconds: number; reply: string }>('/settings/test', {
    method: 'POST',
  })

export interface SavedDoubt {
  concepts?: string[]
  guess?: string
  feedback?: string
  id: string
  note: string
  question: string
  answer: string
  pdf_page: number | null
  printed_page: string | null
  covered: boolean
  verified: boolean
  sources: { number: number; pdf_page: number; printed_page: string; verified: boolean; quote: string }[]
}

export const listDoubts = (bookId: string) => request<SavedDoubt[]>(`/books/${bookId}/doubts`)
export interface Concept {
  words: string
  links: string
  question: string
  others: string[]
  chapters: Record<string, string>
  suggested: string[]
}

export const getConcept = (bookId: string, name: string) =>
  request<Concept>(`/books/${bookId}/concept?name=${encodeURIComponent(name)}`)

export const saveConcept = (bookId: string, name: string, words: string, link_to: string, why: string) =>
  request<Concept>(`/books/${bookId}/concept`, { method: 'PUT', ...jsonBody({ name, words, link_to, why }) })


export interface Highlight {
  id: string
  chapter: string
  pdf_page: number
  printed_page: string
  quote: string
  note: string
}

export const listHighlights = (bookId: string) => request<Highlight[]>(`/books/${bookId}/highlights`)

export const saveHighlight = (bookId: string, pdfPage: number, quote: string) =>
  request<Highlight>(`/books/${bookId}/highlights`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ pdf_page: pdfPage, quote }),
  })

export const saveHighlightNote = (bookId: string, id: string, note: string) =>
  request<{ ok: boolean }>(`/books/${bookId}/highlights/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ note }),
  })

export const removeHighlight = (bookId: string, id: string) =>
  request<{ ok: boolean }>(`/books/${bookId}/highlights/${id}`, { method: 'DELETE' })


// ---- videos ----

export interface TranscriptCue {
  start: number
  end: number
  text: string
}

export interface TranscriptSegment {
  n: number
  start: number
  end: number
  label: string
  text: string
  cues?: TranscriptCue[]
}

export interface TranscriptChapter {
  title: string
  start: number
  first_segment: number
  last_segment: number
  source: 'youtube' | 'auto'
}

export interface Transcript {
  video_id: string | null
  title: string
  url: string | null
  language: string
  generated: boolean
  source: 'youtube-captions' | 'subtitle-file'
  duration: number
  segments: TranscriptSegment[]
  chapters: TranscriptChapter[]
}

export const addVideo = (url: string) =>
  request<Book>('/videos', { method: 'POST', ...jsonBody({ url }) })

export function uploadSubtitles(bookId: string, file: File) {
  const form = new FormData()
  form.append('file', file)
  return request<Book>(`/videos/${bookId}/subtitles`, { method: 'POST', body: form })
}

export const getTranscript = (bookId: string) => request<Transcript>(`/books/${bookId}/transcript`)


// ---- collections ----

export interface Collection {
  id: string
  name: string
  created_at: string
  material_count: number
}

export interface CollectionDetail extends Collection {
  members: Book[]
}

export interface CollectionSource {
  number: number
  book_id: string
  book_title: string
  kind: 'pdf' | 'video'
  pdf_page: number // the segment number for a video
  label: string // "346" or "12:34"
  start: number | null // seconds, videos only
  url: string | null
  text: string
  quote: string
  verified: boolean
}

export interface CollectionAnswer {
  question: string
  answer: string
  covered: boolean
  sources: CollectionSource[]
  verified: boolean
  reason: 'no_evidence' | 'quote_not_found' | null
  warnings: string[]
  retrieved: { number: number; book_title: string; label: string; kind: 'pdf' | 'video'; distance: number; preview: string }[]
  unmatched_quotes: string[]
  queries: string[]
  notes_error?: string | null
  uncited_sentences: string[]
  concepts: string[]
  note: string | null
}

export const listCollections = () => request<Collection[]>('/collections')
export const getCollection = (id: string) => request<CollectionDetail>(`/collections/${id}`)
export const createCollection = (name: string) =>
  request<Collection>('/collections', { method: 'POST', ...jsonBody({ name }) })
export const renameCollection = (id: string, name: string) =>
  request<Collection>(`/collections/${id}`, { method: 'PATCH', ...jsonBody({ name }) })
export const deleteCollection = (id: string) =>
  request<{ ok: boolean }>(`/collections/${id}`, { method: 'DELETE' })
export const moveToCollection = (bookId: string, collectionId: string | null) =>
  request<Book>(`/books/${bookId}/collection`, { method: 'PUT', ...jsonBody({ collection_id: collectionId }) })
export const refreshCollectionNotes = (id: string) =>
  request<{ hub: string; materials: number; shared_concepts: number }>(`/collections/${id}/notes`, { method: 'POST' })
export const askCollection = (id: string, question: string) =>
  request<CollectionAnswer>(`/collections/${id}/doubts`, { method: 'POST', ...jsonBody({ question }) })

// ---- suggested bridges ----

export interface BridgeSide {
  id: string // path of the concept note inside the vault
  name: string
  material: string
  excerpt: string
}

export interface Bridge {
  a: BridgeSide
  b: BridgeSide
  score: number
}

export interface BridgeResult {
  bridges: Bridge[]
  concept_count: number
  material_count: number
}

export const findBridges = (id: string, minScore?: number) =>
  request<BridgeResult>(`/collections/${id}/bridges${minScore ? `?min_score=${minScore}` : ''}`)
export const acceptBridge = (id: string, a: string, b: string) =>
  request<unknown>(`/collections/${id}/bridges/accept`, { method: 'POST', ...jsonBody({ a, b }) })
export const dismissBridge = (id: string, a: string, b: string) =>
  request<unknown>(`/collections/${id}/bridges/dismiss`, { method: 'POST', ...jsonBody({ a, b }) })
export const undoBridge = (id: string, a: string, b: string) =>
  request<unknown>(`/collections/${id}/bridges/undo`, { method: 'POST', ...jsonBody({ a, b }) })

// ---- explore connections ----

export interface StartingPoint {
  id: string
  name: string
  material: string
}

export interface ExploreNote {
  id: string
  name: string
  material: string
  excerpt: string
  score: number
  obsidian: string
  linked: boolean
}

export interface ExplorePassage {
  book_id: string
  book_title: string
  kind: 'pdf' | 'video'
  pdf_page: number
  label: string
  start: number | null
  text: string
  distance: number
}

export interface ExploreResult {
  start: { kind: 'concept' | 'doubt' | 'text'; id: string | null; label: string }
  passages: ExplorePassage[]
  concepts: ExploreNote[]
  doubts: ExploreNote[]
  warnings: string[]
}

export const getStartingPoints = (id: string) =>
  request<{ concepts: StartingPoint[]; doubts: StartingPoint[] }>(`/collections/${id}/ideas`)
export const exploreConnections = (id: string, kind: 'concept' | 'doubt' | 'text', ref: string) =>
  request<ExploreResult>(`/collections/${id}/explore`, { method: 'POST', ...jsonBody({ kind, ref }) })

// ---- concept map ----

export interface MapNode {
  id: string
  name: string
  material: string
  excerpt: string
  kind: 'concept' | 'doubt'
  why: 'center' | 'linked' | 'same_name' | 'similar'
  score: number
  obsidian: string
  evidence?: { note: string; line: string }[]
}
export interface MapResult {
  center: MapNode
  neighbours: MapNode[]
}
export const getConceptMap = (id: string, center: string) =>
  request<MapResult>(`/collections/${id}/map?center=${encodeURIComponent(center)}`)
export const explainLink = (id: string, a: string, b: string) =>
  request<{ explanation: string; question: string }>(`/collections/${id}/map/explain`, { method: 'POST', ...jsonBody({ a, b }) })
export const linkFeedback = (id: string, explanation: string, question: string, answer: string) =>
  request<{ feedback: string }>(`/collections/${id}/map/feedback`, { method: 'POST', ...jsonBody({ explanation, question, answer }) })

export const listExplainedPages = (bookId: string) => request<number[]>(`/books/${bookId}/explanations`)
export const deleteBook = (id: string) => request<{ ok: boolean }>(`/books/${id}`, { method: 'DELETE' })
