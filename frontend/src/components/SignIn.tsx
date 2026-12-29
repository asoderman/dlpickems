import { useSearchParams } from 'react-router-dom'
import './SignIn.css'

const PROBLEMS: Record<string, string> = {
  failed: 'Steam sign-in did not work. Please try again.',
  unavailable: 'Steam could not be reached. Please try again in a moment.',
}

/** A plain link: signing in leaves the site for Steam and comes back. */
export function SignInLink() {
  return (
    <a href="/api/auth/login" className="sign-in-link">
      Sign in through Steam
    </a>
  )
}

/** Shown in place of something that needs an account. */
export function SignInPrompt({ children }: { children: string }) {
  const [params] = useSearchParams()
  const problem = PROBLEMS[params.get('sign-in') ?? '']
  return (
    <div className="sign-in-prompt">
      {problem !== undefined && (
        <p className="error" role="alert">
          {problem}
        </p>
      )}
      <p>{children}</p>
      <SignInLink />
    </div>
  )
}
