import '@fontsource/source-sans-3/latin-400.css'
import '@fontsource/source-sans-3/latin-600.css'
import '@fontsource/source-sans-3/latin-700.css'
import { Component, useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import Alerts from './pages/Alerts'
import Audit from './pages/Audit'
import BankDemo from './pages/BankDemo'
import BankNetwork from './pages/BankNetwork'
import CentralDashboard from './pages/CentralDashboard'
import { BankRoom, ServerRoom } from './pages/Training'
import AnalystDashboard from './pages/AnalystDashboard'
import InvestigationReports from './pages/InvestigationReports'
import Payments from './pages/Payments'
import Research from './pages/Research'
import Simulation from './pages/Simulation'
import './style.css'
import { AnalystLogin, AnalystStatus, AuthProvider, CentralAdminLogin, useAnalyst } from './auth'

const BANK_MENU = [
  ['/', 'Dashboard'], ['/alerts', 'Alerts'], ['/payments', 'All Payments'],
  ['/reports', 'Investigation Reports'], ['/teacher', 'Teacher Model'],
]
const CENTRAL_MENU = [
  ['/admin', 'Central Dashboard'], ['/admin/network', 'Bank Network'], ['/admin/federation', 'Federation'],
  ['/admin/trust', 'Trust and Contributions'], ['/admin/simulation', 'Fraud Pattern Evolution'],
  ['/admin/monitoring', 'System Monitoring'], ['/admin/payment', 'One Payment'],
]

function Sidebar() {
  const here = useLocation().pathname
  const { session } = useAnalyst()
  const menu = session?.role === 'central_admin' ? CENTRAL_MENU : session?.role === 'bank_analyst' ? BANK_MENU : []
  const home = session?.role === 'central_admin' ? '/admin' : '/'
  return <aside className="side">
    <Link to={home} className="brand">FinShield<small>{session?.role === 'central_admin' ? 'Central administration' : session?.role === 'bank_analyst' ? `${session.bank} analyst portal` : 'Fraud detection platform'}</small></Link>
    {menu.length > 0 && <nav aria-label="Main">{menu.map(([path, name]) => <Link key={path} to={path} className={path === here ? 'active' : ''} aria-current={path === here ? 'page' : undefined}>{name}</Link>)}</nav>}
  </aside>
}

function PortalChoice() {
  return <section className="analyst-login portal-choice"><h1>Choose your FinShield portal</h1><p className="lead">Sign in with your bank analyst account or central admin account.</p>
    <div className="portal-options"><Link className="portal-option" to="/login/analyst"><b>Bank Analyst Portal</b><span>Aurora, Borealis or Cobalt investigation workspace</span></Link>
      <Link className="portal-option" to="/login/central"><b>Central Admin Portal</b><span>Federation, trust, network and system monitoring</span></Link></div>
  </section>
}

function RootRoute() {
  const { session } = useAnalyst()
  if (!session) return <PortalChoice />
  return session.role === 'central_admin' ? <Navigate to="/admin" replace /> : <AnalystDashboard />
}

function PortalLogin({ role }) {
  const { session } = useAnalyst()
  if (session) return <Navigate to={session.role === 'central_admin' ? '/admin' : '/'} replace />
  return role === 'central_admin' ? <CentralAdminLogin /> : <AnalystLogin />
}

function Gate({ role, children }) {
  const { session } = useAnalyst()
  if (!session) return <Navigate to={role === 'central_admin' ? '/login/central' : '/login/analyst'} replace />
  if (session.role !== role) return <Navigate to={session.role === 'central_admin' ? '/admin' : '/'} replace />
  return children
}

class AppErrorBoundary extends Component {
  state = { error: null }
  static getDerivedStateFromError(error) { return { error } }
  componentDidCatch(error, info) { console.error('FinShield render error', error, info) }
  render() {
    if (this.state.error) return <main className="app-error"><h1>FinShield could not render this page</h1><p>The page hit an unexpected frontend error. Your saved work has not been changed.</p><pre>{this.state.error.message}</pre><button className="primary" onClick={() => window.location.reload()}>Reload FinShield</button></main>
    return this.props.children
  }
}

createRoot(document.getElementById('root')).render(
  <AppErrorBoundary><BrowserRouter><AuthProvider><Sidebar /><main><AnalystStatus /><Routes>
    <Route path="/" element={<RootRoute />} />
    <Route path="/login/analyst" element={<PortalLogin role="bank_analyst" />} />
    <Route path="/login/central" element={<PortalLogin role="central_admin" />} />

    <Route path="/alerts" element={<Gate role="bank_analyst"><Alerts /></Gate>} />
    <Route path="/payments" element={<Gate role="bank_analyst"><Payments /></Gate>} />
    <Route path="/reports" element={<Gate role="bank_analyst"><InvestigationReports /></Gate>} />
    <Route path="/teacher" element={<Gate role="bank_analyst"><BankRoom /></Gate>} />

    <Route path="/admin" element={<Gate role="central_admin"><CentralDashboard /></Gate>} />
    <Route path="/admin/network" element={<Gate role="central_admin"><BankNetwork /></Gate>} />
    <Route path="/admin/federation" element={<Gate role="central_admin"><ServerRoom /></Gate>} />
    <Route path="/admin/trust" element={<Gate role="central_admin"><Research /></Gate>} />
    <Route path="/admin/simulation" element={<Gate role="central_admin"><Simulation /></Gate>} />
    <Route path="/admin/monitoring" element={<Gate role="central_admin"><Audit /></Gate>} />
    <Route path="/admin/payment" element={<Gate role="central_admin"><BankDemo /></Gate>} />

    <Route path="*" element={<Navigate to="/" replace />} />
  </Routes></main></AuthProvider></BrowserRouter></AppErrorBoundary>,
)
