import { useState } from 'react'
import { type RelatedDoubt, type SavedDoubt, listDoubts } from '../api/client'
import MathText from './MathText'

interface Props {
  bookId: string
  item: RelatedDoubt
  onGoToPage: (page: number) => void
}

export default function RelatedDoubtLink({ bookId, item, onGoToPage }: Props) {
  const [open, setOpen] = useState(false)
  const [saved, setSaved] = useState<SavedDoubt | null>(null)
  const [error, setError] = useState('')

  async function toggle() {
    if (open) {
      setOpen(false)
      return
    }
    setOpen(true)
    setSaved(null)
    setError('')
    try {
      const found = (await listDoubts(bookId)).find((d) => d.note === item.note)
      if (found) setSaved(found)
      else setError('That note is no longer in the vault.')
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const page = saved?.pdf_page

  return (
    <div className="related">
      <p className="meta">
        Related earlier doubt:{' '}
        <button type="button" onClick={toggle} aria-expanded={open}>
          {item.question} (p. {item.printed_page || '?'})
        </button>
      </p>
      {open && (
        <blockquote>
          {error && <p className="error">{error}</p>}
          {!error && !saved && <p className="meta">Loading…</p>}
          {saved && <MathText text={saved.answer} />}
          {saved && !saved.verified && <p className="warn">⚠ This earlier answer was not verified.</p>}
          {page != null && <button type="button" onClick={() => onGoToPage(page)}>Go to that page</button>}
        </blockquote>
      )}
    </div>
  )
}
