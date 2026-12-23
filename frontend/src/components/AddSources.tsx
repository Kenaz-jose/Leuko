import { useState } from 'react'
import { type Book, listBooks, moveToCollection } from '../api/client'

export default function AddSources({ collectionId, memberIds }: { collectionId: string; memberIds: string[] }) {
  const [books, setBooks] = useState<Book[]>([])
  const load = () => listBooks().then(setBooks).catch(() => {})
  const others = books.filter((b) => b.status === 'ready' && !memberIds.includes(b.id))
  return (
    <details className="menu add" onToggle={load}>
      <summary>+ Add sources</summary>
      <div>
        {others.length === 0 && <span className="meta">Nothing else to add. Upload new sources in the Library.</span>}
        {others.map((b) => (
          // reload so the collection, its map and its questions all see the new source
          <button key={b.id} onClick={() => moveToCollection(b.id, collectionId).then(() => window.location.reload())}>{b.title}</button>
        ))}
      </div>
    </details>
  )
}
