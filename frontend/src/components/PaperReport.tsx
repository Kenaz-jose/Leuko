interface Point { text: string; quote: string; page: number; verified: boolean }
export interface Report {
  type: string; authors: string; doi: string; glance: string; note: string
  unsorted?: number; reviewed?: boolean; check_error?: string; columns: string[]; rows: string[][]; terms: string[][]; concerns: string[]
  parts: Record<'GOAL' | 'STUDIED' | 'METHOD' | 'TAKEAWAY' | 'LIMITATION' | 'OPEN', Point[]>
  findings: Record<string, Point[]>
}

function Block({ title, points, always }: { title: string; points: Point[]; always?: boolean }) {
  if (!points.length && !always) return null
  return (
    <section>
      <h4>{title}</h4>
      {!points.length && <p className="meta">None stated.</p>}
      <ul>{points.map((p, i) => (
        <li key={i}>{p.text}
          <details className="source"><summary>p. {p.page}{p.verified ? '' : ' · quote not found'}</summary><q>{p.quote}</q></details>
        </li>
      ))}</ul>
    </section>
  )
}

export default function PaperReport({ report: r }: { report: Report }) {
  return (
    <div className="report">
      <p className="meta">{[r.authors, r.type, r.doi].filter(Boolean).join(' · ')}</p>
      {!!r.unsorted && <p role="alert">The model could not sort {r.unsorted} points. Click Rewrite report.</p>}
      {r.reviewed === false && <p className="meta">{r.check_error ? `The final check failed: ${r.check_error}` : 'The final check against the paper is skipped with local models.'}</p>}
      {!r.glance && <p role="alert">The summary and table could not be written. Click Finish report.</p>}
      <h4>At a glance</h4>
      <p>{r.glance}</p>
      <Block title="Goal" points={r.parts.GOAL} />
      <Block title="What was studied" points={r.parts.STUDIED} />
      <Block title="Method" points={r.parts.METHOD} />
      {Object.entries(r.findings).map(([topic, points]) => <Block key={topic} title={`Findings: ${topic}`} points={points} />)}
      {r.rows.length > 0 && (
        <section>
          <h4>Comparison</h4>
          <p className="meta">Assembled by the model. Check values against the paper.</p>
          <div className="scroll"><table>
            <thead><tr>{r.columns.map((c, i) => <th key={i}>{c}</th>)}</tr></thead>
            <tbody>{r.rows.map((row, i) => <tr key={i}>{row.map((c, j) => <td key={j}>{c}</td>)}</tr>)}</tbody>
          </table></div>
        </section>
      )}
      <Block title="Takeaways" points={r.parts.TAKEAWAY} />
      <Block title="Limitations stated by the authors" points={r.parts.LIMITATION} always />
      {r.concerns.length > 0 && <section><h4>Possible concerns (the model’s view)</h4><ul>{r.concerns.map((c, i) => <li key={i}>{c}</li>)}</ul></section>}
      <Block title="Open questions" points={r.parts.OPEN} always />
      {r.terms.length > 0 && <section><h4>Terms</h4><ul>{r.terms.map((t, i) => <li key={i}><strong>{t[0]}</strong>: {t[1]}</li>)}</ul></section>}
      <p className="meta">Saved in your vault: {r.note}</p>
    </div>
  )
}
