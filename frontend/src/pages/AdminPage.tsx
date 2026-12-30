import { lazy, Suspense } from 'react'
import { Link } from 'react-router-dom'
import { SignInPrompt } from '../components/SignIn'
import { SitePage } from '../components/SitePage'
import { useSession } from '../hooks/useSession'

// Its own file, so that only admins download it.
const AdminTabs = lazy(() => import('../components/admin/AdminTabs'))

export function AdminPage() {
  const { user, loading, error } = useSession()
  if (user?.is_admin) {
    return (
      <Suspense fallback={<SitePage loading>{null}</SitePage>}>
        <AdminTabs />
      </Suspense>
    )
  }
  return (
    <SitePage error={error} loading={loading}>
      <h1>Admin</h1>
      {user === null ? (
        <SignInPrompt>Sign in with an admin account to continue.</SignInPrompt>
      ) : (
        <p>Your account doesn&apos;t have access to this page.</p>
      )}
      <Link to="/">← Back to site</Link>
    </SitePage>
  )
}
