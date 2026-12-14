import { Component, type ReactNode } from 'react'

export default class ErrorBoundary extends Component<
  { children: ReactNode },
  { error: Error | null }
> {
  state = { error: null as Error | null }

  static getDerivedStateFromError(error: Error) {
    return { error }
  }

  render() {
    if (this.state.error) {
      return (
        <main className="page">
          <p className="error">Something went wrong on this page: {this.state.error.message}</p>
          <a href="/">← Library</a>
        </main>
      )
    }
    return this.props.children
  }
}