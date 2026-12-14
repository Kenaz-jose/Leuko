import { useState } from 'react'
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
  onPageCount: (count: number) => void
}

export default function PdfViewer({ url, page, onPageCount }: Props) {
  const [ref, width] = useElementWidth<HTMLDivElement>()
  const [error, setError] = useState<string | null>(null)

  return (
    <div ref={ref} className="pdf-frame">
      {error && <p className="error">{error}</p>}
      <Document
        file={url}
        onLoadSuccess={({ numPages }) => onPageCount(numPages)}
        onLoadError={(e) => setError(`Could not load the PDF: ${e.message}`)}
        loading={<p className="meta">Loading PDF…</p>}
      >
        <Page pageNumber={page} width={Math.max(width, 200)} />
      </Document>
    </div>
  )
}