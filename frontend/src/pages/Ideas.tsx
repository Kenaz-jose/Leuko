import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { type Collection, listCollections } from '../api/client'
import CollectionPage from './CollectionPage'
import '../home.css'

const TABS = { map: 'Map', bridges: 'Bridges', explore: 'Explore' } as const
type View = keyof typeof TABS

export default function Ideas() {
  const [params, setParams] = useSearchParams()
  const [collections, setCollections] = useState<Collection[] | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    listCollections().then(setCollections).catch((e: Error) => setError(e.message))
  }, [])

  const picked = collections?.find((c) => c.id === params.get('c')) ?? collections?.[0]
  const tab = params.get('tab') ?? ''
  const view: View = tab in TABS ? (tab as View) : 'map'
  const open = (c: string, t: View) => setParams({ c, tab: t }, { replace: true })

  return (
    <main className="home ideas">
      <header className="home-top">
        <h1>Ideas</h1>
        {picked && (
          <select aria-label="Collection" value={picked.id} onChange={(e) => open(e.target.value, view)}>
            {collections?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        )}
      </header>
      {error && <p className="error">{error}</p>}
      {!collections && !error && <p className="meta">Loading…</p>}
      {collections?.length === 0 && <p>Create a collection in the Library and add materials to it. Their ideas appear here.</p>}
      {picked && (
        <>
          <div className="filters">
            {(Object.keys(TABS) as View[]).map((t) => (
              <button key={t} aria-pressed={view === t} onClick={() => open(picked.id, t)}>{TABS[t]}</button>
            ))}
          </div>
          <CollectionPage key={picked.id} ideas={{ id: picked.id, view }} />
        </>
      )}
    </main>
  )
}
