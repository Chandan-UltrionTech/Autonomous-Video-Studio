import { ArrowLeft, Check, Download, FileText, Film, Play, RotateCcw, ShieldCheck, Square } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useParams } from 'react-router-dom'
import { request, safeExternal, safeMedia } from './api'
import type { Account, Identity, Job, JobEvent, Metadata, Review, Version } from './api'
import { can, DataDetails, dateTime, Empty, ErrorNotice, Field, fieldText, Heading, isActive, Loading, Panel, Status, useAction, useIntentKey, useResource, words } from './ui'

function mediaBytes(bytes: number) {
  return bytes >= 1048576 ? `${(bytes / 1048576).toFixed(1)} MB` : `${Math.ceil(bytes / 1024)} KB`
}
function timestamp(seconds: number) {
  const whole = Math.floor(seconds)
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`
}
function accountName(account: Account) {
  return account.label ?? account.name ?? words(account.platform ?? account.provider ?? account.id)
}
function localDateTime(value?: string | null) {
  if (!value) return undefined
  const schedule = new Date(value)
  const local = new Date(schedule.getTime() - schedule.getTimezoneOffset() * 60_000)
  return Number.isNaN(local.getTime()) ? undefined : local.toISOString().slice(0, 16)
}

function DecisionForm({ job, version }: { job: Job; version: Version }) {
  const path = `/videos/${encodeURIComponent(job.id)}/reviews`
  const accounts = useResource<Account[]>('/publish-accounts')
  const keyFor = useIntentKey()
  const [validation, setValidation] = useState('')
  const defaults = job.reviews?.find(review => review.version_id === version.id && review.decision === 'approve' && !review.revoked_at)?.release ?? version.metadata
  const spec = version.spec ?? job.spec
  const action = useAction((body: {
    decision: string; asset_version_id: string; artifact_sha256: string; confirm_publish_policy: boolean
    metadata?: Metadata; comments?: string; scene_ids?: string[]
  }) => request(path, { method: 'POST', body, idempotencyKey: keyFor(body) }))
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const button = (event.nativeEvent as SubmitEvent).submitter
    const decision = button instanceof HTMLButtonElement ? button.value : 'approve'
    const comments = fieldText(form, 'comments')
    if (decision !== 'approve' && !comments) {
      setValidation('Add feedback so the production team knows what to change.')
      return
    }
    if (decision === 'approve' && (!form.has('confirm') || !fieldText(form, 'title'))) {
      setValidation('Enter a title and confirm the exact video, metadata, and destination accounts.')
      return
    }
    setValidation('')
    const schedule = fieldText(form, 'schedule')
    action.mutate({
      decision, asset_version_id: version.id, artifact_sha256: version.sha256, confirm_publish_policy: form.has('confirm'),
      comments: comments || undefined, scene_ids: form.getAll('scene_id').map(String),
      metadata: decision === 'approve' ? {
        title: fieldText(form, 'title'), caption: fieldText(form, 'caption'), privacy: fieldText(form, 'privacy'),
        account_ids: form.getAll('account_id').map(String), made_for_kids: form.has('made_for_kids'), contains_synthetic_media: form.has('synthetic'),
        scheduled_at: schedule ? new Date(schedule).toISOString() : undefined,
      } : undefined,
    })
  }
  return <Panel title="Review decision">
    <form onSubmit={submit} className="panel-body stack">
      <p className="muted">Approval applies to this version’s checksum and the publication details below.</p>
      <Field label="Publication title"><input name="title" maxLength={100} defaultValue={defaults?.title ?? spec?.publishing?.suggested_title ?? job.title ?? job.topic} /></Field>
      <Field label="Caption or description"><textarea name="caption" rows={3} maxLength={2200} defaultValue={defaults?.caption ?? spec?.publishing?.suggested_caption} /></Field>
      <Field label="Privacy"><select name="privacy" defaultValue={defaults?.privacy ?? 'private'}><option value="private">Private</option><option value="unlisted">Unlisted</option><option value="public">Public</option></select></Field>
      <ErrorNotice error={accounts.error} />
      {accounts.data?.length ? <fieldset className="field-box"><legend>Destination accounts</legend>
        {accounts.data.map(account => <label className="check" key={account.id}><input name="account_id" type="checkbox" value={account.id}
          disabled={account.status !== 'ready'} defaultChecked={account.status === 'ready' && (defaults?.account_ids ?? job.config?.stage3.destination_account_ids ?? []).includes(account.id)} />{accountName(account)} <Status value={account.status} /></label>)}
      </fieldset> : !accounts.isPending && !accounts.error && <p className="muted">No destination accounts are connected.</p>}
      <label className="check"><input type="checkbox" name="made_for_kids" defaultChecked={defaults?.made_for_kids} />Made for kids</label>
      <label className="check"><input type="checkbox" name="synthetic" defaultChecked={defaults?.contains_synthetic_media ?? true} />Contains synthetic or altered media requiring disclosure</label>
      <Field label="Approved publication time (optional)" hint="Uses your local time. Leave empty to allow immediate queuing."><input name="schedule" type="datetime-local" defaultValue={localDateTime(defaults?.scheduled_at)} /></Field>
      <Field label="Feedback" hint="Include a timestamp or choose scenes when requesting a revision."><textarea name="comments" rows={3} maxLength={4000} placeholder="At 0:12, slow the transition and check the pronunciation." /></Field>
      {spec?.scenes?.length ? <details className="data-details"><summary>Choose revision scenes</summary>
        {spec.scenes.map(scene => <label key={scene.id} className="check"><input name="scene_id" type="checkbox" value={scene.id} />{timestamp(scene.start_seconds)} {scene.purpose}</label>)}
      </details> : null}
      <label className="check approval-check"><input type="checkbox" name="confirm" />I confirm this exact version, metadata, destinations, and publishing policy.</label>
      <ErrorNotice error={validation || action.error} />
      <div className="actions">
        {job.status !== 'rejected' && <button className="button primary" value="approve" disabled={action.isPending}><Check size={16} aria-hidden />Approve version</button>}
        <button className="button" value="revision" disabled={action.isPending}>Request revision</button>
        {job.status !== 'rejected' && <button className="button danger" value="reject" disabled={action.isPending}>Reject</button>}
      </div>
    </form>
  </Panel>
}

function PublishForm({ job, review }: { job: Job; review: Review }) {
  const accounts = useResource<Account[]>('/publish-accounts')
  const keyFor = useIntentKey()
  const action = useAction((body: { job_id: string; account_id: string; scheduled_at?: string }) =>
    request('/publications', { method: 'POST', body, idempotencyKey: keyFor(body) }))
  const allowed = accounts.data?.filter(account => review.release?.account_ids?.includes(account.id))
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    action.mutate({ job_id: job.id, account_id: fieldText(form, 'account_id'), scheduled_at: review.release?.scheduled_at ?? undefined })
  }
  return <Panel title="Publish approved version">
    <form onSubmit={submit} className="panel-body stack">
      <ErrorNotice error={accounts.error || action.error} />
      {accounts.isPending && <Loading />}
      {accounts.data && !allowed?.length && <p className="muted">This approval has no connected destination accounts.</p>}
      {allowed?.length ? <>
        <Field label="Approved destination"><select name="account_id" required>{allowed.map(account => <option key={account.id} value={account.id}>{accountName(account)} ({words(account.status.toLowerCase())})</option>)}</select></Field>
        <p className="muted">{review.release?.scheduled_at ? `Approved publication time ${dateTime(review.release.scheduled_at)}` : 'Approved for immediate queuing.'}</p>
        <button className="button primary" disabled={action.isPending}>{action.isPending ? 'Queuing…' : 'Queue publication'}</button>
        {action.isSuccess && <div className="notice good" role="status">Publication queued. <Link to="/publishing">Track the result</Link>.</div>}
      </> : null}
    </form>
  </Panel>
}

function VideoVersion({ job, version, user }: { job: Job; version: Version; user: Identity }) {
  const video = useRef<HTMLVideoElement>(null)
  const [safeZone, setSafeZone] = useState(false)
  const [playbackError, setPlaybackError] = useState('')
  const file = version.artifacts.find(artifact => ['rendered_video', 'video', 'mp4'].includes(artifact.kind) || artifact.mime === 'video/mp4')
  const captions = version.artifacts.find(artifact => artifact.mime === 'text/vtt' || artifact.url?.endsWith('.vtt'))
  const url = safeMedia(file?.url)
  const captionUrl = safeMedia(captions?.url)
  const current = version.id === job.active_version_id
  const approval = job.reviews?.find(review => review.version_id === version.id && review.decision === 'approve' && !review.revoked_at)
  const spec = version.spec ?? (current ? job.spec : null)
  const probe = version.qa?.ffprobe as { streams?: { codec_type?: string; width?: number; height?: number; r_frame_rate?: string }[]; format?: { duration?: string } } | undefined
  const videoStream = probe?.streams?.find(stream => stream.codec_type === 'video')
  const audioPresent = probe?.streams?.some(stream => stream.codec_type === 'audio')
  const duration = Number(probe?.format?.duration)
  const rate = videoStream?.r_frame_rate?.split('/').map(Number)
  const fps = rate?.length === 2 && rate[1] > 0 ? Math.round(rate[0] / rate[1] * 100) / 100 : undefined
  const warnings = [version.qa?.warnings, version.qa?.publication_blockers].flatMap(category =>
    Array.isArray(category) ? category.filter((item): item is string => typeof item === 'string') : [],
  )
  const comparison = job.versions?.find(item => item.number === version.number - 1)
  return <>
    <div className="review-grid">
      <Panel title={`Version ${version.number} preview`} className="preview-panel"
        actions={url && <button className="button compact" type="button" aria-pressed={safeZone} onClick={() => setSafeZone(!safeZone)}>{safeZone ? 'Hide safe zone' : 'Show safe zone'}</button>}>
        {url ? <div className="player-box"><div className="player">
          <video ref={video} src={url} controls playsInline preload="metadata" aria-label={`Preview for ${job.title ?? job.topic}`}
            onError={() => setPlaybackError('The preview could not be played. Refresh the page or download the stored MP4.')}>
            {captionUrl && <track kind="captions" src={captionUrl} srcLang={job.config?.language ?? 'en'} label="Captions" />}
          </video>
          {safeZone && <div className="safe-zone" aria-hidden />}
        </div></div> : <Empty title="Preview unavailable" description="This version has no authorized MP4 preview URL." />}
        <ErrorNotice error={playbackError} />
      </Panel>
      <div className="stack">
        <Panel title="Quality assurance">
          <div className="panel-body stack">
            {typeof version.qa?.gate === 'string' && <Status value={version.qa.gate} />}
            {typeof version.qa?.passed === 'boolean' && <Status value={version.qa.passed ? 'pass' : 'failed'} />}
            <dl className="detail-grid">
              {Number.isFinite(duration) && <div><dt>Duration</dt><dd>{duration} seconds</dd></div>}
              {videoStream?.width && videoStream.height && <div><dt>Resolution</dt><dd>{videoStream.width} × {videoStream.height}</dd></div>}
              {fps !== undefined && <div><dt>Frame rate</dt><dd>{fps} fps</dd></div>}
              {audioPresent !== undefined && <div><dt>Audio stream</dt><dd>{audioPresent ? 'Present' : 'Absent'}</dd></div>}
            </dl>
            {[...new Set(warnings)].map(warning => <p className="notice attention" key={warning}>{warning}</p>)}
            <DataDetails title="Full QA report" value={version.qa} />
            <div className="checksum"><span>SHA-256</span><code>{version.sha256}</code></div>
            {comparison && <details className="data-details"><summary>Compare with version {comparison.number}</summary>
              <dl className="detail-grid"><div><dt>Previous title</dt><dd>{comparison.spec?.title ?? comparison.metadata?.title ?? 'Unavailable'}</dd></div>
                <div><dt>Current title</dt><dd>{spec?.title ?? version.metadata?.title ?? 'Unavailable'}</dd></div>
                <div><dt>Previous scenes</dt><dd>{comparison.spec?.scenes.length ?? 'Unavailable'}</dd></div>
                <div><dt>Current scenes</dt><dd>{spec?.scenes.length ?? 'Unavailable'}</dd></div>
              </dl><div className="checksum"><span>Previous SHA-256</span><code>{comparison.sha256}</code></div>
            </details>}
          </div>
        </Panel>
        {current && ['awaiting_review', 'approved', 'rejected'].includes(job.status) && can(user, 'reviewer', 'approver') && <DecisionForm job={job} version={version} />}
        {current && approval && ['approved', 'scheduled', 'publishing', 'published'].includes(job.status) && can(user, 'publisher') && <PublishForm job={job} review={approval} />}
        <Panel title="Download artifacts">
          {version.artifacts.length ? <ul className="file-list">{version.artifacts.map(artifact => {
            const raw = safeMedia(artifact.url)
            const link = raw?.startsWith('/api/') ? `${raw}${raw.includes('?') ? '&' : '?'}download=true` : raw
            return <li key={artifact.id}><FileText size={17} aria-hidden /><span>{words(artifact.kind)}<small>{mediaBytes(artifact.bytes)}</small></span>
              {link && <a className="icon-button" href={link} download aria-label={`Download ${words(artifact.kind)}`} title="Download artifact"><Download size={17} aria-hidden /></a>}
            </li>
          })}</ul> : <Empty title="No downloadable files" />}
        </Panel>
      </div>
    </div>
    {spec && <Panel title="Script, scenes, and claims">
      <div className="panel-body stack">
        {spec.hook && <p className="lead">{spec.hook}</p>}
        {spec.scenes?.map(scene => <article className="evidence" key={scene.id}>
          <div className="evidence-title">
            {url ? <button type="button" className="button compact" onClick={() => { if (video.current) { video.current.currentTime = scene.start_seconds; video.current.focus() } }}>
              <Play size={13} aria-hidden />{timestamp(scene.start_seconds)}
            </button> : <small>{timestamp(scene.start_seconds)}</small>}
            <h3>{scene.purpose}</h3>
          </div>
          {scene.narration && <p>{scene.narration}</p>}
          {scene.visual_direction && <small>{scene.visual_direction}</small>}
        </article>)}
        {spec.source_claims?.map(claim => <article className="evidence" key={claim.id}>
          <strong>{claim.claim}</strong><small>Recorded confidence {Math.round(claim.confidence * 100)}%</small>
          {claim.source_urls.map(item => {
            const link = safeExternal(item)
            return link && <a href={link} key={item} target="_blank" rel="noreferrer">{link}</a>
          })}
        </article>)}
        <DataDetails title="Validated video specification" value={spec} />
        <DataDetails title="Version provenance" value={version.provenance} />
      </div>
    </Panel>}
  </>
}

export function JobPage({ user }: { user: Identity }) {
  const { id = '' } = useParams()
  const path = `/videos/${encodeURIComponent(id)}`
  const job = useResource<Job>(path, { poll: 4000 })
  const events = useResource<JobEvent[]>(`${path}/events`, { poll: 3000 })
  const [live, setLive] = useState<{ path: string; connected: boolean; events: JobEvent[] }>({ path: '', connected: false, events: [] })
  const [selectedVersion, setVersion] = useState('')
  const keyFor = useIntentKey()
  const action = useAction((operation: 'retry' | 'cancel') => request(`${path}/${operation}`, { method: 'POST', idempotencyKey: keyFor({ id, operation }) }))
  const value = job.data
  const active = value ? isActive(value.status) : false
  useEffect(() => {
    if (!active) return
    const stream = new EventSource(`/api/v1${path}/events`)
    stream.onopen = () => setLive(previous => ({
      path, connected: true, events: previous.path === path ? previous.events : [],
    }))
    stream.onmessage = event => {
      try {
        const record = JSON.parse(event.data) as JobEvent
        if (!record.id || typeof record.message !== 'string') return
        setLive(previous => {
          const observed = previous.path === path ? previous.events : []
          return observed.some(item => item.id === record.id) ? previous : { path, connected: true, events: [...observed, record] }
        })
      } catch {
        // JSON replay remains available when the stream returns an unreadable event.
      }
    }
    stream.onerror = () => setLive(previous => ({ ...previous, connected: false }))
    return () => stream.close()
  }, [active, path])
  const eventRows = new Map((events.data ?? []).map(record => [record.id, record]))
  if (live.path === path) live.events.forEach(record => eventRows.set(record.id, record))
  const visibleEvents = [...eventRows.values()].sort((a, b) => Number(b.id) - Number(a.id))
  const versions = value?.versions ?? []
  const activeVersion = versions.find(version => version.id === value?.active_version_id) ?? versions[0]
  const version = versions.find(item => item.id === selectedVersion) ?? activeVersion
  return <>
    <Link className="back-link" to="/jobs"><ArrowLeft size={15} aria-hidden />Jobs</Link>
    {job.isPending && <Loading />}
    <ErrorNotice error={job.error || action.error} />
    {value && <>
      <Heading title={value.title || value.topic || 'Video job'} description={`${words(value.entry_mode)} production`}
        actions={<><Status value={value.status} />{can(user, 'producer') && <>
          {version && value.config && <Link className="button" to="/create" state={{ config: {
            ...value.config, topic: undefined, stage3: { ...value.config.stage3, destination_account_ids: [] },
          } }}>Reuse settings</Link>}
          {isActive(value.status) && value.status !== 'cancellation_requested' && <button type="button" className="button" disabled={action.isPending} onClick={() => action.mutate('cancel')}><Square size={15} aria-hidden />Request cancellation</button>}
          {['failed', 'blocked_external', 'blocked'].includes(value.status) && <button type="button" className="button" disabled={action.isPending} onClick={() => action.mutate('retry')}><RotateCcw size={15} aria-hidden />Retry job</button>}
        </>}</>} />
      <div className="stack">
        <ErrorNotice error={value.error} />
        <Panel title="Production details" actions={versions.length > 0 && <select aria-label="Artifact version" value={version?.id ?? ''} onChange={event => setVersion(event.target.value)}>
          {versions.map(item => <option key={item.id} value={item.id}>Version {item.number}{item.id === value.active_version_id ? ' (current)' : ''}</option>)}
        </select>}>
          <div className="panel-body">
            <dl className="detail-grid"><div><dt>Research provider</dt><dd>{value.stage1_provider ? words(value.stage1_provider) : 'Unresolved'}</dd>{value.stage1_model && <small>{value.stage1_model}</small>}</div>
              <div><dt>Production provider</dt><dd>{value.stage2_provider ? words(value.stage2_provider) : 'Unresolved'}</dd>{value.stage2_model && <small>{value.stage2_model}</small>}</div>
              <div><dt>Created</dt><dd>{dateTime(value.created_at)}</dd></div><div><dt>Updated</dt><dd>{dateTime(value.updated_at)}</dd></div></dl>
            {value.remote_id && <div className="checksum"><span>Remote session</span><code>{value.remote_id}</code></div>}
          </div>
        </Panel>
        {version ? <VideoVersion key={version.id} job={value} version={version} user={user} /> : <Panel title="Video preview">
          <Empty title="No rendered version yet" description="The player will open when the worker stores a validated MP4." action={<Film size={16} aria-hidden />} />
        </Panel>}
        {value.reviews?.length ? <Panel title="Review history">
          <div className="panel-body stack">{value.reviews.map(review => <article className="evidence" key={review.id}>
            <div className="evidence-title"><ShieldCheck size={17} aria-hidden /><strong>{words(review.decision)}</strong>{review.revoked_at && <Status value="revoked" />}</div>
            <small>{dateTime(review.created_at)}{review.reviewer_id && ` by ${review.reviewer_id}`}</small>
            {review.comments && <p>{review.comments}</p>}
            <DataDetails title="Approved metadata snapshot" value={review.release} />
          </article>)}</div>
        </Panel> : null}
        <Panel title="Job activity" actions={<span className="muted">{active && live.path === path && live.connected ? 'Live events' : 'Refreshes every 3 seconds'}</span>}>
          {events.isPending && <Loading />}
          <ErrorNotice error={events.error} />
          {(events.data || visibleEvents.length > 0) && (visibleEvents.length ? <ol className="timeline">{visibleEvents.map(event => <li key={event.id}>
            <div className="timeline-dot" aria-hidden /><div><div className="event-header"><Status value={event.status} /><time dateTime={event.created_at}>{dateTime(event.created_at)}</time></div>
              <p>{event.message}</p><DataDetails title="Event details" value={event.details} /></div>
          </li>)}</ol> : <Empty title="No recorded events" />)}
        </Panel>
        <Panel title="Production records"><div className="panel-body stack">
          <DataDetails title="Research dossier" value={value.research} />
          <DataDetails title="Requested production settings" value={value.config} />
          <DataDetails title="Applied production settings" value={value.applied} />
          <DataDetails title="Recorded usage and costs" value={value.usage} />
        </div></Panel>
      </div>
    </>}
  </>
}
