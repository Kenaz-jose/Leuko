import { useCallback, useEffect, useState } from 'react'
import { Document, Page, pdfjs } from 'react-pdf'
import 'react-pdf/dist/Page/AnnotationLayer.css'
import 'react-pdf/dist/Page/TextLayer.css'
import { useElementWidth } from '../hooks/useElementWidth'

pdfjs.GlobalWorkerOptions.workerSrc = new URL(
  'pdfjs-dist/build/pdf.worker.min.mjs',
  import.meta.url,
).toString()

interface Props {
  url: string
  page: number
  quote?: string
  saved?: string[]
  onHighlight?: (text: string) => void
  onPageCount: (count: number) => void
}

export default function PdfViewer({ url, page, quote, saved = [], onHighlight, onPageCount }: Props) {
  const [ref, width] = useElementWidth<HTMLDivElement>()
  const [error, setError] = useState<string | null>(null)

  const [layer, setLayer] = useState(0)
  // react-pdf rebuilds the whole text layer whenever this callback changes, so it must stay the same function
  const onTextLayer = useCallback(() => setLayer((n) => n + 1), [])

  const [pick, setPick] = useState<{ text: string; x: number; y: number } | null>(null)

  // mark the saved highlights and the quoted evidence on the page, ignoring spaces and punctuation
  useEffect(() => {
    const spans = Array.from(document.querySelectorAll<HTMLElement>('.pdf-frame .textLayer span'))
      .filter((s) => s.childElementCount === 0)
    spans.forEach((s) => s.classList.remove('evidence', 'saved'))
    const squash = (t: string) => t.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '')
    const parts = spans.map((s) => squash(s.textContent ?? ''))
    const all = parts.join('')
    const mark = (text: string, cls: string) => {
      const target = squash(text)
      const start = target.length >= 10 ? all.indexOf(target) : -1
      if (start < 0) return
      let at = 0
      spans.forEach((s, i) => {
        const end = at + parts[i].length
        if (parts[i] && end > start && at < start + target.length) s.classList.add(cls)
        at = end
      })
    }
    saved.forEach((q) => mark(q, 'saved'))
    mark(quote ?? '', 'evidence')
    spans.find((s) => s.classList.contains('evidence'))?.scrollIntoView({ block: 'center' })
  }, [quote, layer, saved.join('\n')])

  useEffect(() => setPick(null), [page])

  // a selection inside the page offers a Highlight button next to it
  const offerHighlight = () => {
    const sel = window.getSelection()
    const text = sel?.toString().split(/\s+/).filter(Boolean).join(' ') ?? ''
    if (!sel || sel.rangeCount === 0 || text.length < 10 || !onHighlight) return setPick(null)
    if (!ref.current?.contains(sel.anchorNode)) return setPick(null)
    const box = sel.getRangeAt(0).getBoundingClientRect()
    // keep the button on screen when the selection ends near the bottom edge
    setPick({ text, x: box.left + box.width / 2, y: Math.min(box.bottom, window.innerHeight - 52) })
  }

  // listen on the whole document: a drag often ends outside the page
  useEffect(() => {
    const done = (e: Event) => {
      if ((e.target as HTMLElement).closest?.('.pick')) return
      setTimeout(offerHighlight, 0) // let the browser finish updating the selection
    }
    document.addEventListener('pointerup', done)
    return () => document.removeEventListener('pointerup', done)
  })

  return (
    <>
    <div ref={ref} className="pdf-frame">
      {error && <p className="error">{error}</p>}
      <Document
        file={url}
        onLoadSuccess={({ numPages }) => onPageCount(numPages)}
        onLoadError={(e) => setError(`Could not load the PDF: ${e.message}`)}
        loading={<p className="meta">Loading PDF…</p>}
      >
        <Page pageNumber={page} width={Math.max(width, 200)} onRenderTextLayerSuccess={onTextLayer} />
      </Document>
    </div>
      {pick && (
        <button
          className="pick"
          style={{ left: pick.x, top: pick.y + 6 }}
          onMouseDown={(e) => e.preventDefault()}
          onClick={() => {
            onHighlight?.(pick.text)
            window.getSelection()?.removeAllRanges()
            setPick(null)
          }}
        >
          Highlight
        </button>
      )}
    </>
  )
}