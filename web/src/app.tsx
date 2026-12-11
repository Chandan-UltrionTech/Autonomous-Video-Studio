import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Activity, AudioLines, Clapperboard, Gauge, LayoutGrid, LibraryBig, ListVideo, LogOut, Menu, Plug, Plus, RadioTower, Send, Settings, ShieldCheck, X } from 'lucide-react'
import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { ApiError, request } from './api'
import type { Identity } from './api'
import { Overview, JobIndex } from './overview'
import { CreatePage, AutopilotPage } from './production'
import { JobPage } from './review'
import { ConnectionsPage, PublishingPage, OperationsPage } from './operations'
import { can, ErrorNotice, Field, fieldText, Loading, useAction, useResource } from './ui'

const navigation = [
  { to: '/', label: 'Overview', icon: LayoutGrid },
  { to: '/autopilot', label: 'Autopilot', icon: RadioTower },
  { to: '/jobs', label: 'Jobs', icon: ListVideo },
  { to: '/review', label: 'Review queue', icon: ShieldCheck },
  { to: '/library', label: 'Library', icon: LibraryBig },
  { to: '/publishing', label: 'Publishing', icon: Send },
  { to: '/connections', label: 'Connections', icon: Plug },
  { to: '/usage', label: 'Usage', icon: Gauge },
  { to: '/settings', label: 'Settings', icon: Settings },
]

function Brand() {
  return <span className="brand"><span className="brand-icon"><Clapperboard size={20} aria-hidden /></span><span>Studio<span className="brand-sub">Autonomous Video</span></span></span>
}
function Login() {
  const action = useAction((form: FormData) => request<Identity>('/auth/login', {
    method: 'POST',
    body: { email: fieldText(form, 'email'), password: String(form.get('password') ?? ''), workspace: fieldText(form, 'workspace') || undefined },
  }))
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    action.mutate(new FormData(event.currentTarget))
  }
  return <main className="auth">
    <div className="auth-brand"><Brand /></div>
    <section className="auth-card">
      <h1>Sign in to Studio</h1><p>Access your production workspace.</p>
      <form onSubmit={submit} className="stack">
        <Field label="Email"><input required type="email" name="email" autoComplete="username" /></Field>
        <Field label="Password"><input required type="password" name="password" autoComplete="current-password" /></Field>
        <Field label="Workspace" hint="Enter your workspace slug if your administrator provided one."><input name="workspace" autoComplete="organization" /></Field>
        <ErrorNotice error={action.error} />
        <button className="button primary" disabled={action.isPending}>{action.isPending ? 'Signing in…' : 'Sign in'}</button>
      </form>
    </section>
  </main>
}

function Studio({ user }: { user: Identity }) {
  const [mobileOpen, setMobileOpen] = useState(false)
  const client = useQueryClient()
  const location = useLocation()
  const logout = useMutation({
    mutationFn: () => request('/auth/logout', { method: 'POST' }),
    onSuccess: async () => {
      await client.cancelQueries({ queryKey: ['studio'] })
      client.setQueryData<Identity | null>(['studio', '/me'], null)
      client.removeQueries({ queryKey: ['studio'], predicate: query => query.queryKey[1] !== '/me' })
    },
  })
  const isAdmin = can(user)
  const isProducer = can(user, 'producer')
  const isReviewer = can(user, 'reviewer', 'approver')
  const navLinks = navigation.filter(item =>
    item.to === '/connections' || item.to === '/usage' || item.to === '/settings' ? isAdmin
      : item.to === '/autopilot' ? isProducer : item.to === '/review' ? isReviewer : true,
  )
  const area = navLinks.find(item => item.to === location.pathname)?.label
    ?? (location.pathname.startsWith('/jobs/') ? 'Job detail' : 'Create video')
  return <div className="shell">
    <a className="skip" href="#main-content">Skip to content</a>
    <aside id="studio-nav" className={`sidebar ${mobileOpen ? 'open' : ''}`}>
      <Link to="/" className="brand-link" onClick={() => setMobileOpen(false)}><Brand /></Link>
      <nav aria-label="Studio navigation">
        {isProducer && <Link className="button primary new-video" to="/create" onClick={() => setMobileOpen(false)}><Plus size={18} aria-hidden />New video</Link>}
        {navLinks.map(({ to, label, icon: Icon }) => <NavLink key={to} to={to} end={to === '/'} onClick={() => setMobileOpen(false)}>
          <Icon size={17} aria-hidden />{label}
        </NavLink>)}
      </nav>
      <div className="sidebar-foot"><Activity size={16} aria-hidden /><span>Production workspace</span></div>
    </aside>
    <div className="shell-main">
      <header className="topbar">
        <div className="breadcrumb">
          <button className="icon-button mobile-menu" type="button" aria-expanded={mobileOpen} aria-controls="studio-nav" aria-label={mobileOpen ? 'Close navigation' : 'Open navigation'} onClick={() => setMobileOpen(!mobileOpen)}>{mobileOpen ? <X size={20} /> : <Menu size={20} />}</button>
          <span className="workspace"><AudioLines size={15} aria-hidden />{user.workspace_name}</span><span className="crumb-divider">/</span><span>{area}</span>
        </div>
        <div className="account">
          <span className="avatar" aria-hidden>{user.email.charAt(0).toUpperCase()}</span>
          <div><strong>{user.email}</strong><small>{user.roles.join(', ')}</small></div>
          <button className="icon-button" type="button" aria-label="Sign out" title="Sign out" disabled={logout.isPending} onClick={() => logout.mutate()}><LogOut size={17} aria-hidden /></button>
        </div>
      </header>
      <main id="main-content" className="main-content" tabIndex={-1}>
        <ErrorNotice error={logout.error} />
        <Routes>
          <Route index element={<Overview user={user} />} />
          <Route path="/create" element={isProducer ? <CreatePage /> : <Navigate to="/" replace />} />
          <Route path="/autopilot" element={isProducer ? <AutopilotPage /> : <Navigate to="/" replace />} />
          <Route path="/jobs" element={<JobIndex kind="jobs" />} />
          <Route path="/jobs/:id" element={<JobPage user={user} />} />
          <Route path="/review" element={isReviewer ? <JobIndex kind="review" /> : <Navigate to="/" replace />} />
          <Route path="/library" element={<JobIndex kind="library" />} />
          <Route path="/publishing" element={<PublishingPage user={user} />} />
          <Route path="/connections" element={isAdmin ? <ConnectionsPage /> : <Navigate to="/" replace />} />
          <Route path="/usage" element={isAdmin ? <OperationsPage kind="usage" /> : <Navigate to="/" replace />} />
          <Route path="/settings" element={isAdmin ? <OperationsPage kind="settings" /> : <Navigate to="/" replace />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  </div>
}

export function App() {
  const identity = useResource<Identity | null>('/me')
  if (identity.isPending) return <main className="initial-state"><Loading /></main>
  if (identity.data === null || (identity.error instanceof ApiError && identity.error.status === 401)) return <Login />
  if (identity.error || !identity.data) return <main className="initial-state stack">
    <Brand /><ErrorNotice error={identity.error} /><button type="button" className="button" onClick={() => void identity.refetch()}>Reconnect</button>
  </main>
  return <Studio user={identity.data} />
}
