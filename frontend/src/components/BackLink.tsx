import { Link } from 'react-router-dom'
import './backLink.css'

export default function BackLink() {
  return (
    <Link to="/library" className="back-link">
      <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round">
        <path d="M4 4h5v16H4zM9 4h5v16H9zM15.5 5l4-1 2.5 15-4 1z" />
      </svg>
      Library
    </Link>
  )
}
