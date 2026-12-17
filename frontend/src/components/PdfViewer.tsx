import { useEffect, useState } from 'react'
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
  onPageCount: (count: number) => void
}

export default function PdfViewer({ url, page, quote, onPageCount }: Props) {
  const [ref, width] = useElementWidth<HTMLDivElement>()
  const [error, setError] = useState<string | null>(null)

  const [layer, setLayer] = useState(0)

  // mark the quoted evidence on the page, ignoring spaces and punctuation
  useEffect(() => {
    const spans = Array.from(document.querySelectorAll<HTMLElement>('.pdf-frame .textLayer span'))
      .filter((s) => s.childElementCount === 0)
    spans.forEach((s) => s.classList.remove('evidence'))
    const squash = (t: string) => t.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '')
    const parts = spans.map((s) => squash(s.textContent ?? ''))
    const target = squash(quote ?? '')
    const start = target.length >= 10 ? parts.join('').indexOf(target) : -1
    if (start < 0) return
    let at = 0
    spans.forEach((s, i) => {
      const end = at + parts[i].length
      if (parts[i] && end > start && at < start + target.length) {
        s.classList.add('evidence')
      }
      at = end
    })
    spans.find((s) => s.classList.contains('evidence'))?.scrollIntoView({ block: 'center' })
  }, [quote, layer])

  return (
    <div ref={ref} className="pdf-frame">
      {error && <p className="error">{error}</p>}
      <Document
        file={url}
        onLoadSuccess={({ numPages }) => onPageCount(numPages)}
        onLoadError={(e) => setError(`Could not load the PDF: ${e.message}`)}
        loading={<p className="meta">Loading PDF…</p>}
      >
        <Page pageNumber={page} width={Math.max(width, 200)} onRenderTextLayerSuccess={() => setLayer((n) => n + 1)} />
      </Document>
    </div>
  )
}