import { Link, useParams, useSearchParams } from 'react-router-dom'
import CollectionPage from './CollectionPage'

const TABS = { '': 'Sources & chat', map: 'Concept map', bridges: 'Bridges', explore: 'Explore' } as const

export default function CollectionHub() {
  const { collectionId = '' } = useParams()
  const tab = useSearchParams()[0].get('tab') ?? ''
  const view = tab === 'map' || tab === 'bridges' || tab === 'explore' ? tab : ''
  return (
    <div className="hub">
      <div className="tabbar" role="navigation" aria-label="Collection">
        {Object.entries(TABS).map(([key, label]) => (
          <Link key={key} to={key ? `?tab=${key}` : '?'} aria-current={view === key ? 'page' : undefined}>{label}</Link>
        ))}
      </div>
      <CollectionPage key={collectionId} ideas={view ? { id: collectionId, view } : undefined} />
    </div>
  )
}
