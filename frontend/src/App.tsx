import { BrowserRouter, Route, Routes } from 'react-router-dom'
import Library from './pages/Library'
import Reader from './pages/Reader'
import Settings from './pages/Settings'
import ChapterNotes from './pages/ChapterNotes'
import ErrorBoundary from './components/ErrorBoundary'
import VideoReader from './pages/VideoReader'
import CollectionPage from './pages/CollectionPage'

export default function App() {
  return (
    <BrowserRouter>
      <ErrorBoundary>
      <Routes>
        <Route path="/" element={<Library />} />
        <Route path="/read/:bookId" element={<Reader />} />
        <Route path="/notes/:bookId" element={<ChapterNotes />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="/watch/:bookId" element={<VideoReader />} />
        <Route path="/collection/:collectionId" element={<CollectionPage />} />
      </Routes>
      </ErrorBoundary>
    </BrowserRouter>
  )
}