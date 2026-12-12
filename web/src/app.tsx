import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Activity, AudioLines, Bell, Clapperboard, Gauge, LayoutGrid, LibraryBig, ListVideo, LogOut, Menu, Plug, Plus, RadioTower, Send, Settings, ShieldCheck, X } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { ApiError, request } from './api'
import type { Identity, NotificationPreferences, StudioNotification } from './api'
import { Overview, JobIndex } from './overview'
import { CreatePage, AutopilotPage } from './production'
import { JobPage } from './review'
import { ConnectionsPage, PublishingPage, OperationsPage } from './operations'
import { can, dateTime, Empty, ErrorNotice, Field, fieldText, Heading, Loading, Panel, useAction, useResource } from './ui'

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

const notificationLabels: Record<keyof NotificationPreferences, string> = {
  failures: 'Production failures and interruptions',
  approvals: 'Videos awaiting review',
  deliverables: 'Saved production outputs',
  publishing: 'Publishing results',
  budgeting: 'Budget warnings',
  toasts: 'Show new updates while I work',
}

function notificationDestination(item: StudioNotification) {
  const fragment = item.artifact_id ? `#artifact-${encodeURIComponent(item.artifact_id)}` : ''
  return `/jobs/${encodeURIComponent(item.job_id)}${fragment}`
}

function Notifications({ items, settings }: { items: StudioNotification[]; settings?: NotificationPreferences }) {
  const change = useAction((path: string) => request(`/notifications/${path}`, { method: 'PUT' }))
  const save = useAction((body: NotificationPreferences) => request('/notification-preferences', { method: 'PUT', body }))
  const update = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    save.mutate(Object.fromEntries(Object.keys(notificationLabels).map(key => [key, values.has(key)])) as NotificationPreferences)
  }
  return <>
    <Heading title="Notifications" />
    <ErrorNotice error={change.error || save.error} />
    <Panel title="Production updates" actions={items.some(item => !item.read) &&
      <button className="button compact" type="button" disabled={change.isPending} onClick={() => change.mutate('read-all')}>
        Mark all as read
      </button>}>
      {items.length ? <div className="panel-body stack">{items.map(item =>
        <article className="list-row" key={item.id}>
          <div>
            <Link to={notificationDestination(item)}
              onClick={() => { if (!item.read) change.mutate(`${item.id}/read`) }}>{item.title}</Link>
            <p>{item.message}</p><small>{dateTime(item.created_at)}</small>
          </div>
          <div className="actions">
            {!item.read && <button className="button compact" type="button" disabled={change.isPending}
              onClick={() => change.mutate(`${item.id}/read`)}>Mark read</button>}
            <button className="button compact" type="button" disabled={change.isPending} aria-label={`Dismiss update for ${item.title}`}
              onClick={() => change.mutate(`${item.id}/dismiss`)}>Dismiss</button>
          </div>
        </article>
      )}</div> : <Empty title="No production updates yet" />}
    </Panel>
    {settings && <Panel title="Notification preferences">
      <form className="panel-body stack" onSubmit={update}>
        {(Object.keys(notificationLabels) as (keyof NotificationPreferences)[]).map(key =>
          <label className="check" key={key}><input type="checkbox" name={key} defaultChecked={settings[key]} />{notificationLabels[key]}</label>
        )}
        <div className="actions"><button className="button primary compact" disabled={save.isPending}>Save notification preferences</button></div>
        {save.isSuccess && <p role="status">Notification preferences saved.</p>}
      </form>
    </Panel>}
  </>
}

function Studio({ user }: { user: Identity }) {
  const [mobileOpen, setMobileOpen] = useState(false)
  const client = useQueryClient()
  const location = useLocation()
  const notifications = useResource<StudioNotification[]>('/notifications', { poll: 5000 })
  const noticeSettings = useResource<NotificationPreferences>('/notification-preferences')
  const unread = notifications.data?.filter(item => !item.read).length ?? 0
  const latest = useRef<number | null>(null)
  const [toast, setToast] = useState<StudioNotification>()
  useEffect(() => {
    if (!notifications.data || !noticeSettings.isSuccess) return
    const newest = notifications.data[0]
    const previous = latest.current
    latest.current = Math.max(previous ?? 0, newest?.id ?? 0)
    if (previous === null || !newest || newest.id <= previous || newest.read || !noticeSettings.data?.toasts) return
    setToast(newest)
  }, [notifications.data, noticeSettings.isSuccess, noticeSettings.data?.toasts])
  useEffect(() => {
    if (!toast) return
    const close = window.setTimeout(() => setToast(undefined), 6000)
    return () => window.clearTimeout(close)
  }, [toast])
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
    ?? (location.pathname === '/notifications' ? 'Notifications' : location.pathname.startsWith('/jobs/') ? 'Job detail' : 'Create video')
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
          <Link className="icon-button" to="/notifications" aria-label={unread ? `Notifications, ${unread} unread` : 'Notifications'} title="Notifications">
            <Bell size={17} aria-hidden />{unread > 0 && <span className="notification-count" aria-hidden>{unread}</span>}
          </Link>
          <span className="avatar" aria-hidden>{user.email.charAt(0).toUpperCase()}</span>
          <div><strong>{user.email}</strong><small>{user.roles.join(', ')}</small></div>
          <button className="icon-button" type="button" aria-label="Sign out" title="Sign out" disabled={logout.isPending} onClick={() => logout.mutate()}><LogOut size={17} aria-hidden /></button>
        </div>
      </header>
      <main id="main-content" className="main-content" tabIndex={-1}>
        <ErrorNotice error={logout.error} />
        {toast && <div className="notice good workspace-toast" role="status">
          <Link to={notificationDestination(toast)} onClick={() => setToast(undefined)}>{toast.message}</Link>
          <button className="icon-button" type="button" aria-label="Close notification" onClick={() => setToast(undefined)}><X size={16} /></button>
        </div>}
        <Routes>
          <Route index element={<Overview user={user} />} />
          <Route path="/create" element={isProducer ? <CreatePage /> : <Navigate to="/" replace />} />
          <Route path="/autopilot" element={isProducer ? <AutopilotPage /> : <Navigate to="/" replace />} />
          <Route path="/jobs" element={<JobIndex kind="jobs" />} />
          <Route path="/jobs/:id" element={<JobPage user={user} />} />
          <Route path="/notifications" element={<>
            {notifications.isPending && <Loading />}
            <ErrorNotice error={notifications.error || noticeSettings.error} />
            {notifications.data && <Notifications items={notifications.data} settings={noticeSettings.data} />}
          </>} />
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
