import type { PageExplanation } from '../api/client'
import MathText from './MathText'

interface Props {
  page: number
  explanation?: PageExplanation
  loading: boolean
  error?: string
  onExplain: (refresh: boolean) => void
}

export default function ExplanationPanel({ page, explanation, loading, error, onExplain }: Props) {
  return (
    <section className="explain">
      {!explanation && !loading && <button onClick={() => onExplain(false)}>Explain page {page}</button>}
      {loading && <p className="meta">Explaining page {page}… a new page can take a minute or two with a local model.</p>}
      {error && <p className="error">{error}</p>}

      {explanation && (
        <>
          <p className="meta">
            PDF page {explanation.pdf_page}
            {explanation.printed_page ? ` · printed page ${explanation.printed_page}` : ''}
          </p>
          <MathText text={explanation.explanation} />
          {explanation.unchecked_numbers.length > 0 && (
            <p className="warn">
              ⚠ Check these numbers against the page: {explanation.unchecked_numbers.join(', ')}
            </p>
          )}
          {explanation.terms.length > 0 && (
            <p className="terms">
              {explanation.terms.map((t) => (
                <span key={t} className="chip">{t}</span>
              ))}
            </p>
          )}
          <button onClick={() => onExplain(true)} disabled={loading}>Explain again</button>
        </>
      )}
    </section>
  )
}