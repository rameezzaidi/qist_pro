import { Fragment, StrictMode, useCallback, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Navigate, NavLink, Route, Routes, useLocation } from 'react-router-dom'
import { api, token, fmtDate } from './api'
import { App, Form, Loading, Modal, useApp } from './ui'
import Dashboard from './pages/Dashboard'
import { Customers, Contracts, NewSale, ContractView } from './pages/Sales'
import { Scheduler, Payments, Reminders, Expenses, Reports } from './pages/Operations'
import { Branches, Users, Settings, Audit } from './pages/Admin'
import { Overview, Companies, Plans } from './pages/Platform'
import Products from './pages/Stock'
import { Returns, Complaints } from './pages/Service'
import { Closing, Suppliers, Claims, Approvals } from './pages/Money'
import { Defaulters, Field } from './pages/Recovery'
import { Import, Backups } from './pages/Tools'
import Portal from './pages/Portal'
import Serials from './pages/Serials'
import Profit from './pages/Profit'
import Accounting from './pages/Accounting'
import { Confirm, Select2, TopBar } from './ui'
import Pricing from './pages/Pricing'
import CustomerProfile from './pages/CustomerProfile'
import './styles.css'

const ALL = ['admin', 'accountant']
const SECTIONS = { '/customers': 'Sales', '/scheduler': 'Collections', '/defaulters': 'Recovery', '/closing': 'Accounts', '/pricing': 'Administration' }
const MENU = [
  ['/', 'Dashboard', '◧', ALL, Dashboard],
  ['/customers', 'Customers', '☺', ALL, Customers],
  ['/sales/new', 'New Sale', '✚', ALL, NewSale],
  ['/contracts', 'Contracts', '▤', ALL, Contracts],
  ['/approvals', 'Sale Approvals', '✓', ALL, Approvals],
  ['/products', 'Products & Stock', '▦', ALL, Products],
  ['/serials', 'IMEI / Serials', '#', ALL, Serials],
  ['/returns', 'Sale Returns', '↩', ALL, Returns],
  ['/complaints', 'Complaints', '☏', ALL, Complaints],
  ['/scheduler', 'Installment Scheduler', '◷', ALL, Scheduler],
  ['/payments', 'Payments', '₨', ALL, Payments],
  ['/online', 'Online Payments', '⇄', ALL, Claims],
  ['/reminders', 'Auto Reminders', '✉', ALL, Reminders],
  ['/defaulters', 'Defaulters & Recovery', '⚑', ALL, Defaulters],
  ['/closing', 'Cash Closing', '▣', ALL, Closing],
  ['/suppliers', 'Supplier Ledger', '⛟', ALL, Suppliers],
  ['/expenses', 'Expenses', '⇣', ALL, Expenses],
  ['/reports', 'Reports', '▥', ALL, Reports],
  ['/profit', 'Profit & Loss', '◔', ['admin'], Profit],
  ['/accounting', 'Ledger & Trial Balance', '⚖', ['admin'], Accounting],
  ['/pricing', 'Charges & Due Dates', '％', ['admin'], Pricing],
  ['/branches', 'Branches', '⌂', ['admin'], Branches],
  ['/users', 'Users & Roles', '⚇', ['admin'], Users],
  ['/import', 'Excel Import', '⇡', ['admin'], Import],
  ['/settings', 'Settings', '⚙', ['admin'], Settings],
  ['/audit', 'Audit Log', '☷', ['admin'], Audit],
  ['/', 'My Route', '⚑', ['recovery'], Field],
  ['/', 'Platform Overview', '◧', ['super_admin'], Overview],
  ['/companies', 'Companies', '⌂', ['super_admin'], Companies],
  ['/plans', 'Plans', '◈', ['super_admin'], Plans],
  ['/backups', 'Backup', '⛁', ['super_admin'], Backups],
]

function Login({ onLogin }) {
  return (
    <div className="login">
      <div className="hero">
        <div className="logo big"><i>Q</i> QistPro</div>
        <h1>Every installment,<br /><em>on time.</em></h1>
        <p>Installment sales, automatic scheduling, reminders and recovery for single and multi-branch businesses.</p>
        <ul><li>Smart installment scheduler</li><li>WhatsApp & SMS reminders</li><li>Branch-wise accounts and reports</li></ul>
      </div>
      <div className="login-card">
        <h2>Sign in</h2>
        <Form label="Sign in" fields={[['email', 'Email', 'email'], ['password', 'Password', 'password']]}
          submit={async (body) => {
            const r = await api('/auth/login', { method: 'POST', body })
            token.set(r.token)
            onLogin(r.user)
          }} />
      </div>
    </div>
  )
}

function Shell({ user, setUser }) {
  const { toast, theme, toggleTheme, branches, branch, setBranch } = useApp()
  const [open, setOpen] = useState(false)
  const [pwd, setPwd] = useState(false)
  const where = useLocation()
  useEffect(() => setOpen(false), [where.pathname])
  const menu = MENU.filter((m) => m[3].includes(user.role))
  const t = user.tenant
  const logout = () => { token.set(null); setUser(null); history.replaceState(null, '', '/') }

  return (
    <div className="shell">
      <aside className={open ? 'open' : ''}>
        <div className="logo"><i>Q</i> QistPro</div>
        <nav>
          {menu.map(([path, label, icon]) => (
            <Fragment key={label}>
              {user.role !== 'super_admin' && SECTIONS[path] && <h6>{SECTIONS[path]}</h6>}
              <NavLink to={path} end={path === '/' || path === '/contracts'}><b>{icon}</b>{label}</NavLink>
            </Fragment>
          ))}
        </nav>
        {t && <div className="plan"><span>{t.plan.name} plan</span><small>Valid till {fmtDate(t.expires_at)}</small></div>}
      </aside>
      <div className="main">
        <div className="topbar">
          <button className="icon-btn menu-btn" onClick={() => setOpen(!open)} aria-label="Menu">☰</button>
          <div className="company">{t ? t.name : 'Software Platform'}</div>
          {t && !t.blocked && user.role !== 'recovery' && (user.role === 'admin' || !user.branch_id ? (
            <Select2 label="Branch" value={branch} onChange={setBranch} options={[['', 'All branches'], ...branches.map((b) => [b.id, b.name])]} />
          ) : <span className="chip">{user.branch_name}</span>)}
          <button className="icon-btn" onClick={toggleTheme} aria-label="Change theme">{theme === 'dark' ? '☀' : '☾'}</button>
          <button className="who" onClick={() => setPwd(true)} title="Change password">
            <i>{user.name[0]}</i><span>{user.name}<small>{user.role.replace('_', ' ')}</small></span>
          </button>
          <button className="btn ghost sm" onClick={logout}>Sign out</button>
        </div>
        <main>
          {t?.blocked ? <div className="blocked"><h2>Access paused</h2><p>{t.blocked}</p></div> : (
            <Routes>
              {menu.map(([path, label, , , Page]) => <Route key={label} path={path} element={<Page />} />)}
              {t && user.role !== 'recovery' && <Route path="/contracts/:id" element={<ContractView />} />}
              {t && user.role !== 'recovery' && <Route path="/customers/:id" element={<CustomerProfile />} />}
              <Route path="*" element={<Navigate to="/" />} />
            </Routes>
          )}
        </main>
      </div>
      {pwd && (
        <Modal title="Change password" onClose={() => setPwd(false)}>
          <Form fields={[['current', 'Current password', 'password'], ['new', 'New password (min 8)', 'password']]}
            submit={async (body) => {
              token.set((await api('/auth/password', { method: 'POST', body })).token)
              toast('Password changed')
              setPwd(false)
            }} />
        </Modal>
      )}
    </div>
  )
}

function Root() {
  const [user, setUser] = useState(token.get() ? undefined : null)
  const [toasts, setToasts] = useState([])
  const [theme, setTheme] = useState(() => localStorage.getItem('qp_theme_v2') || 'light')
  const [branches, setBranches] = useState([])
  const [branch, setBranch] = useState('')

  const dismiss = useCallback((id) => setToasts((t) => t.filter((x) => x.id !== id)), [])
  const toast = useCallback((text, kind = 'ok') => {
    const id = Math.random()
    setToasts((t) => [...t.slice(-3), { id, text, kind }])
    setTimeout(() => dismiss(id), kind === 'err' ? 6000 : 4000)
  }, [dismiss])

  // ask('Delete this?', { tone: 'danger', ok: 'Delete' }) -> Promise<boolean>; replaces the browser's confirm()
  const [question, setQuestion] = useState(null)
  const ask = useCallback((text, opt = {}) => new Promise((resolve) => setQuestion({ text, ...opt, resolve })), [])
  const answer = (yes) => { question.resolve(yes); setQuestion(null) }

  useEffect(() => { document.documentElement.dataset.theme = theme; localStorage.setItem('qp_theme_v2', theme) }, [theme])
  useEffect(() => { if (user === undefined) api('/auth/me').then(setUser).catch(() => setUser(null)) }, [user])

  const reloadBranches = useCallback(() => api('/branches').then(setBranches).catch(() => {}), [])
  useEffect(() => {
    setBranch('')
    setBranches([])
    if (user?.tenant && !user.tenant.blocked && user.role !== 'recovery') reloadBranches()
  }, [user, reloadBranches])

  const ctx = {
    user, toast, ask, theme, toggleTheme: () => setTheme(theme === 'dark' ? 'light' : 'dark'),
    branches, branch, setBranch, reloadBranches,
    bq: branch ? `branch_id=${branch}` : '',
  }

  return (
    <App.Provider value={ctx}>
      {location.pathname.startsWith('/portal') ? <Portal /> : user === undefined ? <Loading /> : user ? <Shell user={user} setUser={setUser} /> : <Login onLogin={setUser} />}
      <div className="toasts" aria-live="polite">
        {toasts.map((t) => (
          <div key={t.id} className={'toast ' + t.kind} role={t.kind === 'err' ? 'alert' : 'status'} onClick={() => dismiss(t.id)}>
            <i className="toast-ico">{t.kind === 'err' ? '!' : '✓'}</i><span>{t.text}</span>
            <em style={{ animationDuration: (t.kind === 'err' ? 6 : 4) + 's' }} />
          </div>
        ))}
      </div>
      <TopBar />
      {question && <Confirm q={question} onAnswer={answer} />}
    </App.Provider>
  )
}

if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js').catch(() => {})
createRoot(document.getElementById('root')).render(<StrictMode><BrowserRouter><Root /></BrowserRouter></StrictMode>)
