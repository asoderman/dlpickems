import { Component, type ReactNode } from 'react'
import { SitePage } from './SitePage'

type ErrorBoundaryProps = {
  /** The current page. Going to another one tries again. */
  path: string
  children: ReactNode
}

/**
 * Shows a message when a page can't be drawn, where React would leave it blank. That
 * includes the admin page's file being gone because the site was updated meanwhile.
 */
export class ErrorBoundary extends Component<
  ErrorBoundaryProps,
  { failed: boolean; path: string }
> {
  state = { failed: false, path: this.props.path }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  static getDerivedStateFromProps(
    { path }: ErrorBoundaryProps,
    state: { path: string },
  ) {
    return path === state.path ? null : { failed: false, path }
  }

  render() {
    if (!this.state.failed) {
      return this.props.children
    }
    return (
      <SitePage>
        <h1>Something went wrong</h1>
        <p>This page could not be shown. Loading it again usually helps.</p>
        <button
          type="button"
          className="site-button"
          onClick={() => window.location.reload()}
        >
          Reload
        </button>
      </SitePage>
    )
  }
}
