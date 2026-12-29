import '@fontsource/source-sans-3/latin-400.css'
import '@fontsource/source-sans-3/latin-600.css'
import '@fontsource/source-sans-3/latin-700.css'
import { useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, Route, Routes, useLocation } from 'react-router-dom'
import About from './pages/About'
import Alerts from './pages/Alerts'
import Audit from './pages/Audit'
import BankDemo from './pages/BankDemo'
import { BankRoom, ServerRoom } from './pages/Training'
import Home from './pages/Home'
import HowItWorks from './pages/HowItWorks'
import Payments from './pages/Payments'
import Research from './pages/Research'
import Results from './pages/Results'
import Simulation from './pages/Simulation'
import System from './pages/System'
import Testing from './pages/Testing'
import './style.css'

const MENU = [
  ['Operations', [['/', 'Dashboard', <Home />], ['/bank', 'One payment', <BankDemo />], ['/payments', 'All payments', <Payments />], ['/alerts', 'Alerts', <Alerts />]]],
  ['Federation', [['/train/aurora', 'Train together'], ['/simulation', 'Simulation', <Simulation />], ['/audit', 'Audit', <Audit />]]],
  ['Evaluation', [['/results', 'Results', <Results />], ['/research', 'Our research', <Research />], ['/how', 'How it works', <HowItWorks />]]],
  ['System', [['/system', 'Design', <System />], ['/tests', 'Test cases', <Testing />], ['/about', 'About', <About />]]],
]

function Sidebar() {
  const here = useLocation().pathname
  const at = (path) => path === here || (path.startsWith('/train') && here.startsWith('/train'))
  useEffect(() => { window.scrollTo(0, 0) }, [here])
  return (
    <aside className="side">
      <Link to="/" className="brand">FinShield<small>Fraud detection platform</small></Link>
      <nav aria-label="Main">{MENU.map(([group, pages]) => (
        <div key={group}><h2>{group}</h2>{pages.map(([path, name]) => (
          <Link key={path} to={path} className={at(path) ? 'active' : ''} aria-current={at(path) ? 'page' : undefined}>{name}</Link>
        ))}</div>
      ))}</nav>
    </aside>
  )
}

createRoot(document.getElementById('root')).render(
  <BrowserRouter>
    <Sidebar />
    <main>
      <Routes>
        {MENU.flatMap(([, list]) => list).filter(([, , page]) => page).map(([path, , page]) => <Route key={path} path={path} element={page} />)}
        <Route path="/train/server" element={<ServerRoom />} />
        <Route path="/train/:bank" element={<BankRoom />} />
      </Routes>
    </main>
  </BrowserRouter>,
)
