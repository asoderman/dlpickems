import { Link } from 'react-router-dom'
import { SitePage } from '../components/SitePage'

export function NotFoundPage() {
  return (
    <SitePage>
      <h1>Page not found</h1>
      <p>There is nothing at this address. The link may be old or mistyped.</p>
      <Link to="/">Go to the home page</Link>
    </SitePage>
  )
}
