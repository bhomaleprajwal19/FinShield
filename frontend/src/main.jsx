import '@fontsource/source-sans-3/latin-400.css'
import '@fontsource/source-sans-3/latin-600.css'
import '@fontsource/source-sans-3/latin-700.css'
import { useEffect } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Link, Route, Routes, useLocation } from 'react-router-dom'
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
  ['Home', [['/', 'Home', <Home />]]],
  ['The idea', [['/how', 'How it works', <HowItWorks />], ['/research', 'Our research', <Research />]]],
  ['Live demo', [
    ['/train/aurora', 'Train together'],
    ['/bank', 'One payment', <BankDemo />],
    ['/payments', 'All payments', <Payments />],
    ['/alerts', 'Alerts', <Alerts />],
    ['/simulation', 'Simulation', <Simulation />],
    ['/audit', 'Audit', <Audit />],
  ]],
  ['Results', [['/results', 'Results', <Results />]]],
  ['System', [['/system', 'Design', <System />], ['/tests', 'Test cases', <Testing />]]],
]

function Header() {
  const here = useLocation().pathname
  const at = (path) => path === here || (path.startsWith('/train') && here.startsWith('/train'))
  const [, pages] = MENU.find(([, list]) => list.some(([path]) => at(path))) ?? MENU[0]
  useEffect(() => { window.scrollTo(0, 0) }, [here])
  return (
    <header>
      <Link to="/" className="brand">FinShield</Link>
      <nav aria-label="Main">{MENU.map(([name, list]) => (
        <Link key={name} to={list[0][0]} className={list === pages ? 'active' : ''}>{name}</Link>
      ))}</nav>
      {pages.length > 1 && <nav className="sub" aria-label="Pages in this part">{pages.map(([path, name]) => (
        <Link key={path} to={path} className={at(path) ? 'active' : ''} aria-current={at(path) ? 'page' : undefined}>{name}</Link>
      ))}</nav>}
    </header>
  )
}

createRoot(document.getElementById('root')).render(
  <BrowserRouter>
    <Header />
    <main>
      <Routes>
        {MENU.flatMap(([, list]) => list).filter(([, , page]) => page).map(([path, , page]) => <Route key={path} path={path} element={page} />)}
        <Route path="/train/server" element={<ServerRoom />} />
        <Route path="/train/:bank" element={<BankRoom />} />
      </Routes>
    </main>
  </BrowserRouter>,
)
