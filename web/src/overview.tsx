import { Activity, ArrowUpRight, CircleCheck, Clapperboard, Film, ListVideo, Plus, RadioTower, ShieldCheck, Wallet } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { safeMedia } from './api'
import type { CreativeProject, Identity, Job, Provider, Rule, UsageResponse } from './api'
import { amount, can, dateTime, Empty, ErrorNotice, Heading, isActive, JobTable, Loading, Panel, Status, useResource, words } from './ui'

const lanes = [
  { title: 'Queued', states: ['queued', 'discovering'] },
  { title: 'Research', states: ['researching', 'scripting', 'spec_validation'] },
  { title: 'Production', states: ['generating', 'rendering', 'qa', 'revision_requested'] },
  { title: 'Review', states: ['awaiting_review'] },
  { title: 'Release', states: ['approved', 'publishing', 'scheduled'] },
]

export function Overview({ user }: { user: Identity }) {
  const producer = can(user, 'producer')
  const admin = can(user)
  const jobs = useResource<Job[]>('/videos', { poll: 5000 })
  const projects = useResource<CreativeProject[]>('/projects?limit=4')
  const providers = useResource<Provider[]>('/providers', { poll: 30_000 })
  const rules = useResource<Rule[]>('/autopilot/rules', { enabled: producer, poll: 30_000 })
  const day = new Date().toISOString().slice(0, 10)
  const usage = useResource<UsageResponse>(`/usage?from_date=${day}&limit=1`, { enabled: admin })
  const ledger = usage.data?.summary?.by_basis
  const amounts = [ledger?.provider_reported?.amount, ledger?.observed?.amount]
    .filter((value): value is number => typeof value === 'number')
  const dailySpend = amounts.length ? amounts.reduce((total, value) => total + value, 0) : undefined
  const activeJobs = jobs.data?.filter(job => isActive(job.status))
  const reviewJobs = jobs.data?.filter(job => job.status === 'awaiting_review')
  const published = jobs.data?.filter(job => job.status === 'published')
  const metrics = [
    { label: 'In production', value: activeJobs?.length, icon: Activity, link: '/jobs' },
    { label: 'Awaiting review', value: reviewJobs?.length, icon: ShieldCheck, link: can(user, 'reviewer', 'approver') ? '/review' : '/jobs' },
    { label: 'Published', value: published?.length, icon: CircleCheck, link: '/publishing' },
    ...(admin ? [{ label: 'Recorded spend today (UTC)', value: dailySpend === undefined ? undefined : amount(dailySpend), icon: Wallet, link: `/usage?from_date=${day}` }] : []),
  ]
  return <>
    <section className="home-start">
      <Heading title="Video studio" description="Start with a brief, or pick up a project in progress."
        actions={producer && <Link className="button primary" to="/create"><Plus size={18} aria-hidden />Create video</Link>} />
      <div className="home-projects">
        <h2>Recent projects</h2>
        {projects.isPending && <Loading />}
        <ErrorNotice error={projects.error} />
        {projects.data?.length === 0 && <p className="muted">Saved projects will appear here.</p>}
        {projects.data?.map(project => <Link key={project.id} className="home-project" to={`/projects/${encodeURIComponent(project.id)}`}>
          <strong>{project.name}</strong><small>{dateTime(project.created_at)}</small>
        </Link>)}
        <Link className="text-link" to="/projects">All projects</Link>
      </div>
    </section>
    <div className="overview-grid">
      <div className="stack">
        <Panel title="Production pipeline" actions={<Link className="text-link" to="/jobs">All jobs <ArrowUpRight size={14} aria-hidden /></Link>}>
          <ErrorNotice error={jobs.error} />
          {jobs.isPending ? <Loading /> : jobs.data && <div className="lanes">
            {lanes.map(({ title, states }) => {
              const items = jobs.data.filter(job => states.includes(job.status))
              return <section className="lane" key={title} aria-label={title}><div className="lane-heading"><h3>{title}</h3><span>{items.length}</span></div>
                {items.slice(0, 3).map(job => <Link className="lane-job" key={job.id} to={`/jobs/${job.id}`}>{job.title || job.topic}<small>{words(job.status)}</small></Link>)}
                {items.length === 0 && <p>No jobs</p>}
                {items.length > 3 && <Link to="/jobs" className="text-link">View {items.length - 3} more</Link>}
              </section>
            })}
          </div>}
        </Panel>
        <Panel title="Recent videos" actions={<Link className="text-link" to="/library">Open library <ArrowUpRight size={14} aria-hidden /></Link>}>
          {jobs.isPending && <Loading />}
          <ErrorNotice error={jobs.error} />
          {jobs.data && (jobs.data.length
            ? <JobTable jobs={jobs.data.slice(0, 6)} />
            : <Empty title="Your first production starts here" description="Create a brief to follow it through production and review."
              action={producer && <Link className="button" to="/create"><Clapperboard size={16} aria-hidden />Create a video</Link>} />)}
        </Panel>
      </div>
      <div className="stack">
        {producer && <Panel title="Autopilot" actions={<Link className="text-link" to="/autopilot">Manage</Link>}>
          <div className="side-panel"><div className="list-row"><RadioTower size={20} aria-hidden />
            <div><strong>Scheduled discovery</strong><p>{rules.data ? `${rules.data.filter(rule => rule.enabled).length} active rules` : 'Checking rules…'}</p></div>
          </div><ErrorNotice error={rules.error} /></div>
        </Panel>}
        <Panel title="Provider readiness" actions={admin && <Link className="text-link" to="/connections/ai">Manage</Link>}>
          {providers.isPending && <Loading />}
          <ErrorNotice error={providers.error} />
          {providers.data && <div className="side-panel provider-summary">
            {providers.data.map(provider => <div className="list-row" key={provider.provider_id}><span>{provider.label}</span><Status value={provider.status} /></div>)}
            {providers.data.length === 0 && <p>No providers are registered.</p>}
          </div>}
        </Panel>
      </div>
    </div>
    <div className="metric-strip home-metrics">{metrics.map(({ label, value, icon: Icon, link }) => <Link className="metric" to={link} key={label}>
      <div><Icon size={17} aria-hidden />{label}</div>
      <strong>{value ?? '—'}</strong>
    </Link>)}</div>
  </>
}

function LibraryCard({ job, first }: { job: Job; first: boolean }) {
  const detail = useResource<Job>(`/videos/${encodeURIComponent(job.id)}`)
  const version = detail.data?.versions?.find(item => item.id === job.active_version_id)
  const thumbnail = safeMedia(version?.artifacts.find(artifact => artifact.kind === 'thumbnail')?.url)
  return <Link to={`/jobs/${encodeURIComponent(job.id)}`} className="library-card">
    <div>{thumbnail ? <img alt="" src={thumbnail} loading={first ? 'eager' : 'lazy'} fetchPriority={first ? 'high' : 'auto'} /> : <Film size={24} aria-hidden />}</div>
    <strong>{job.title || job.topic}</strong><small>{dateTime(job.updated_at)}</small><Status value={job.status} />
  </Link>
}

export function JobIndex({ kind }: { kind: 'jobs' | 'review' | 'library' }) {
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState('')
  const [provider, setProvider] = useState('')
  const [gallery, setGallery] = useState(false)
  const [galleryLimit, setGalleryLimit] = useState(12)
  const path = { jobs: '/videos', review: '/reviews/queue', library: '/library' }[kind]
  const page = {
    jobs: ['Activity', 'Follow queued and active productions, review handoffs, and recover interrupted work.'],
    review: ['Review queue', 'Inspect finished videos, sources, and technical checks before making a decision.'],
    library: ['Library', 'Browse versioned videos and their production artifacts.'],
  }[kind]
  const jobs = useResource<Job[]>(path, { poll: 5000 })
  const filtered = useMemo(() => (jobs.data ?? []).filter(job =>
    (!status || status === job.status) && (!provider || [job.stage1_provider, job.stage2_provider].includes(provider))
    && (!search || `${job.title ?? ''} ${job.topic ?? ''} ${job.id}`.toLowerCase().includes(search.toLowerCase())),
  ), [jobs.data, search, status, provider])
  const statuses = [...new Set(jobs.data?.map(job => job.status))]
  const providerIds = [...new Set(jobs.data?.flatMap(job => [job.stage1_provider, job.stage2_provider]).filter(Boolean))]
  return <>
    <Heading title={page[0]} description={page[1]} />
    <Panel title={kind === 'review' ? 'Ready for a decision' : 'Videos'} actions={kind === 'library' && <div className="actions">
      <button type="button" className="button compact" onClick={() => setGallery(!gallery)}><ListVideo size={16} aria-hidden />{gallery ? 'Show list' : 'Show gallery'}</button>
    </div>}>
      <div className="filter-row">
        <input aria-label="Search videos" placeholder="Search videos" type="search" value={search} onChange={event => setSearch(event.target.value)} />
        {kind !== 'review' && <select aria-label="Filter by status" value={status} onChange={event => setStatus(event.target.value)}><option value="">All statuses</option>{statuses.map(value => <option key={value} value={value}>{words(value)}</option>)}</select>}
        <select aria-label="Filter by provider" value={provider} onChange={event => setProvider(event.target.value)}><option value="">All providers</option>{providerIds.map(value => value && <option key={value} value={value}>{words(value)}</option>)}</select>
      </div>
      {jobs.isPending && <Loading />}
      <ErrorNotice error={jobs.error} />
      {jobs.data && (gallery && filtered.length > 0 ? <>
        <div className="gallery">{filtered.slice(0, galleryLimit).map((job, index) => <LibraryCard job={job} key={job.id} first={index === 0} />)}</div>
        {filtered.length > galleryLimit && <div className="panel-body"><button type="button" className="button" onClick={() => setGalleryLimit(limit => limit + 12)}>Show more videos</button></div>}
      </> : <JobTable jobs={filtered} empty={kind === 'review' && !search ? 'No videos awaiting review' : 'No matching videos'} />)}
    </Panel>
  </>
}
