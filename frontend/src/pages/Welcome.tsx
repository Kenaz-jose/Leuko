import { Link } from 'react-router-dom'

const STEPS = [
  ['Add your sources', 'Upload a PDF or paste a YouTube link in the Library.'],
  ['Group them', 'Create a collection for a subject, then add sources to it.'],
  ['Think first, then check', 'On each page, write your guess before reading the explanation.'],
  ['Ask your doubts', 'Answers point to pages, and your questions are saved as notes.'],
  ['Connect ideas', 'Inside a collection, open the concept map, bridges and explore.'],
]

export default function Welcome() {
  return (
    <main className="home welcome">
      <h1>Understand it, don’t just read it.</h1>
      <p>Leuko is a study partner that keeps you doing the thinking.</p>
      <Link className="primary" to="/library">Explore</Link>
      <ol className="steps">
        {STEPS.map(([title, text], i) => (
          <li key={title}><span>{i + 1}</span><h2>{title}</h2><p>{text}</p></li>
        ))}
      </ol>
      <Link className="primary" to="/library">Go to your library</Link>
    </main>
  )
}
