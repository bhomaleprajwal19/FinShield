import { createContext, useContext, useEffect, useState } from 'react'
import { registerAuthExpiredHandler } from './api'

const Auth = createContext(null)
export const BANK_OPTIONS = [
  ['aurora', 'Aurora Bank'], ['borealis', 'Borealis Credit'], ['cobalt', 'Cobalt Trust'],
]

function detailMessage(detail) {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    const messages = detail.map((item) => typeof item?.msg === 'string' ? item.msg : null).filter(Boolean)
    return messages.length ? messages.join(' ') : null
  }
  return typeof detail?.message === 'string' ? detail.message : null
}

function readAuth() {
  try {
    const stored = sessionStorage.getItem('finshield-analyst-session')
    if (!stored) return { session: null, notice: '' }
    const session = JSON.parse(stored)
    const validRole = session?.role === 'bank_analyst' || session?.role === 'central_admin'
    const validBank = session?.role === 'bank_analyst' && Number.isInteger(session?.bank_index) && BANK_OPTIONS[session.bank_index]?.[1] === session.bank
    const validToken = typeof session?.token === 'string' && session.token.length > 20
    const validIdentity = typeof session?.analyst === 'string' && session.analyst.length > 0
    const validExpiry = typeof session?.expires_at_utc === 'string' && Date.parse(session.expires_at_utc) > Date.now()
    const validPortal = validRole && (session.role === 'central_admin' || validBank)
    if (validPortal && validToken && validIdentity && validExpiry) return { session, notice: '' }
    sessionStorage.removeItem('finshield-analyst-session')
    return { session: null, notice: session?.expires_at_utc && Date.parse(session.expires_at_utc) <= Date.now()
      ? 'Your bank analyst session has expired. Sign in again to continue.'
      : 'The saved sign-in was invalid. Sign in again to continue.' }
  } catch {
    sessionStorage.removeItem('finshield-analyst-session')
    return { session: null, notice: 'The saved sign-in could not be read. Sign in again to continue.' }
  }
}

export function AuthProvider({ children }) {
  const [auth, setAuth] = useState(readAuth)
  const { session, notice } = auth
  const expired = (message) => {
    sessionStorage.removeItem('finshield-analyst-session')
    setAuth({ session: null, notice: message || 'Your bank analyst session has expired. Sign in again to continue.' })
  }
  registerAuthExpiredHandler(expired)
  useEffect(() => {
    const eventExpired = (event) => expired(event.detail)
    window.addEventListener('finshield-auth-expired', eventExpired)
    return () => { window.removeEventListener('finshield-auth-expired', eventExpired); registerAuthExpiredHandler(null) }
  }, [])
  const signIn = async (bank, password) => {
    let response
    try {
      response = await fetch('/api/analyst/session', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ bank, password }) })
    } catch {
      throw new Error('Cannot reach FinShield sign-in. Check that the backend is running, then try again.')
    }
    if (!response.ok) {
      const body = await response.json().catch(() => ({}))
      throw new Error(response.status === 422
        ? 'The sign-in API does not match this app version. Restart the FinShield backend, then try again.'
        : detailMessage(body.detail) || `Sign in failed (HTTP ${response.status}). Check the bank and passcode.`)
    }
    const next = await response.json()
    if (next.role !== 'bank_analyst' || typeof next.token !== 'string' || !Number.isInteger(next.bank_index) || !next.analyst || !next.expires_at_utc) {
      throw new Error('FinShield returned an incomplete sign-in session. Check the backend version and try again.')
    }
    sessionStorage.setItem('finshield-analyst-session', JSON.stringify(next))
    setAuth({ session: next, notice: '' })
  }
  const signInCentral = async (password) => {
    let response
    try {
      response = await fetch('/api/central/session', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ password }) })
    } catch {
      throw new Error('Cannot reach FinShield sign-in. Check that the backend is running, then try again.')
    }
    if (!response.ok) {
      const body = await response.json().catch(() => ({}))
      throw new Error(response.status === 422 ? 'The sign-in API does not match this app version. Restart the FinShield backend, then try again.' : detailMessage(body.detail) || `Central sign in failed (HTTP ${response.status}). Check the passcode.`)
    }
    const next = await response.json()
    if (next.role !== 'central_admin' || typeof next.token !== 'string' || !next.analyst || !next.expires_at_utc) {
      throw new Error('FinShield returned an incomplete central admin session. Check the backend version and try again.')
    }
    sessionStorage.setItem('finshield-analyst-session', JSON.stringify(next))
    setAuth({ session: next, notice: '' })
  }
  const signOut = () => { sessionStorage.removeItem('finshield-analyst-session'); setAuth({ session: null, notice: '' }) }
  return <Auth.Provider value={{ session, notice, signIn, signInCentral, signOut }}>{children}</Auth.Provider>
}

export const useAnalyst = () => useContext(Auth)

export function RequireAnalyst({ children }) {
  const { session, notice } = useAnalyst()
  return session ? children : <AnalystLogin notice={notice} />
}

export function RequireRole({ role, children }) {
  const { session, notice } = useAnalyst()
  if (!session) return role === 'central_admin' ? <CentralAdminLogin notice={notice} /> : <AnalystLogin notice={notice} />
  if (session.role !== role) return <p className="problem" role="alert">This page belongs to the other FinShield portal. Sign out to change role.</p>
  return children
}

export function AnalystLogin({ notice = '' }) {
  const { signIn } = useAnalyst()
  const [bank, setBank] = useState(BANK_OPTIONS[0][0])
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (event) => {
    event.preventDefault(); setBusy(true); setError('')
    try { await signIn(bank, password) } catch (e) { setError(typeof e?.message === 'string' ? e.message : 'Sign-in failed. Restart FinShield and try again.') } finally { setBusy(false) }
  }
  return <section className="analyst-login">
    <h1>Bank analyst sign in</h1>
    <p className="lead">Choose your bank and enter its demo passcode.</p>
    <form onSubmit={submit}>
      <label>Bank<select value={bank} onChange={(e) => setBank(e.target.value)}>{BANK_OPTIONS.map(([slug, name]) => <option key={slug} value={slug}>{name}</option>)}</select></label>
      <label>Demo passcode<input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></label>
      <button className="primary" disabled={busy}>{busy ? 'Signing in…' : 'Sign in'}</button>
    </form>
    {notice && <p className="problem" role="alert">{notice}</p>}
    {error && <p className="problem" role="alert">{error}</p>}
  </section>
}

export function CentralAdminLogin({ notice = '' }) {
  const { signInCentral } = useAnalyst()
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const submit = async (event) => {
    event.preventDefault(); setBusy(true); setError('')
    try { await signInCentral(password) } catch (e) { setError(typeof e?.message === 'string' ? e.message : 'Central sign-in failed. Restart FinShield and try again.') } finally { setBusy(false) }
  }
  return <section className="analyst-login">
    <h1>Central admin sign in</h1>
    <p className="lead">Sign in to monitor FinShield federation and system status.</p>
    <form onSubmit={submit}>
      <label>Central admin passcode<input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></label>
      <button className="primary" disabled={busy}>{busy ? 'Signing in…' : 'Sign in to central admin'}</button>
    </form>
    {notice && <p className="problem" role="alert">{notice}</p>}
    {error && <p className="problem" role="alert">{error}</p>}
  </section>
}

export function AnalystStatus() {
  const { session, signOut } = useAnalyst()
  return <div className="analyst-status">{session ? <><span>{session.analyst} · {session.role === 'central_admin' ? 'Central Admin' : session.bank}</span><button onClick={signOut}>Sign out</button></> : <span>Choose a FinShield portal</span>}</div>
}
