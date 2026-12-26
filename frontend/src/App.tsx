import { useEffect } from 'react'
import { BrowserRouter, Route, Routes, useLocation } from 'react-router-dom'
import Library from './pages/Library'
import Reader from './pages/Reader'
import Settings from './pages/Settings'
import ChapterNotes from './pages/ChapterNotes'
import CollectionHub from './pages/CollectionHub'
import Welcome from './pages/Welcome'
import Research from './pages/Research'
import Shell from './components/Shell'
import ErrorBoundary from './components/ErrorBoundary'
import VideoReader from './pages/VideoReader'

// remembers what was opened last, for "Continue studying" on the home page
function RememberLast() {
  const { pathname } = useLocation()
  useEffect(() => {
    const id = pathname.match(/^\/(?:read|watch)\/([^/]+)/)?.[1]
    try {
      if (id) localStorage.setItem('leuko-last', decodeURIComponent(id))
    } catch { /* storage blocked: the card just stays hidden */ }
  }, [pathname])
  return null
}

export default function App() {
  return (
    <BrowserRouter>
      <ErrorBoundary>
      <RememberLast />
      <Routes>
        <Route path="/" element={<Shell><Welcome /></Shell>} />
        <Route path="/library" element={<Shell><Library /></Shell>} />
        <Route path="/read/:bookId" element={<Reader />} />
        <Route path="/notes/:bookId" element={<ChapterNotes />} />
        <Route path="/research" element={<Shell><Research /></Shell>} />
        <Route path="/settings" element={<Shell><Settings /></Shell>} />
        <Route path="/watch/:bookId" element={<VideoReader />} />
        <Route path="/collection/:collectionId" element={<Shell><CollectionHub /></Shell>} />
      </Routes>
      </ErrorBoundary>
    </BrowserRouter>
  )
}