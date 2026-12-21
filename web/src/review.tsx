import { ArrowLeft, Check, Download, FileText, Film, Play, RotateCcw, ShieldCheck, Square } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useLocation, useParams, useSearchParams } from 'react-router-dom'
import { request, safeExternal, safeMedia } from './api'
import type { Account, DeliveryVariant, Identity, Job, JobDeliveriesResponse, JobEvent, Metadata, ProductionRunSummary, ReferenceAsset, Review, StageArtifact, Version } from './api'
import { DirectVideoGeneratorPanel, HybridEditorPanel } from './editor'
import { amount, can, DataDetails, dateTime, Empty, ErrorNotice, Field, fieldText, Heading, isActive, Loading, Panel, recordedCost, Status, useAction, useIntentKey, useResource, words } from './ui'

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
function recordedSpend(records: Job['usage']) {
  const reported = recordedCost(records, 'provider_reported')
  const observed = recordedCost(records, 'observed')
  return reported === undefined && observed === undefined ? undefined : (reported ?? 0) + (observed ?? 0)
}
function localDateTime(value?: string | null) {
  if (!value) return undefined
  const schedule = new Date(value)
  const local = new Date(schedule.getTime() - schedule.getTimezoneOffset() * 60_000)
  return Number.isNaN(local.getTime()) ? undefined : local.toISOString().slice(0, 16)
}

function DecisionForm({ job, version, canRevise }: { job: Job; version: Version; canRevise: boolean }) {
  const path = `/videos/${encodeURIComponent(job.id)}/reviews`
  const accounts = useResource<Account[]>('/publish-accounts')
  const keyFor = useIntentKey()
  const [validation, setValidation] = useState('')
  const defaults = job.reviews?.find(review => review.version_id === version.id && review.decision === 'approve' && !review.revoked_at)?.release ?? version.metadata
  const spec = version.spec ?? job.spec
  const action = useAction((body: {
    decision: string; asset_version_id: string; artifact_sha256: string; confirm_publish_policy: boolean
    metadata?: Metadata; comments?: string; scene_ids?: string[]; additional_budget_usd?: number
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
    const revisionBudget = Number(fieldText(form, 'revision_budget'))
    if (decision === 'revision' && !revisionBudget) {
      setValidation('Enter the additional amount you authorize for the revision.')
      return
    }
    action.mutate({
      decision, asset_version_id: version.id, artifact_sha256: version.sha256, confirm_publish_policy: form.has('confirm'),
      comments: comments || undefined, scene_ids: form.getAll('scene_id').map(String),
      additional_budget_usd: decision === 'revision' ? revisionBudget : undefined,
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
      {canRevise && <Field label="Additional revision budget (USD)">
        <input name="revision_budget" type="number" min="0.01" max="100" step="0.01" />
      </Field>}
      {canRevise && spec?.scenes?.length ? <details className="data-details"><summary>Choose revision scenes</summary>
        {spec.scenes.map(scene => <label key={scene.id} className="check"><input name="scene_id" type="checkbox" value={scene.id} />{timestamp(scene.start_seconds)} {scene.purpose}</label>)}
      </details> : null}
      <label className="check approval-check"><input type="checkbox" name="confirm" />I confirm this exact version, metadata, destinations, and publishing policy.</label>
      <ErrorNotice error={validation || action.error} />
      <div className="actions">
        {job.status !== 'rejected' && <button className="button primary" value="approve" disabled={action.isPending}><Check size={16} aria-hidden />Approve version</button>}
        {canRevise && <button className="button" value="revision" disabled={action.isPending}>Request revision</button>}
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

function VersionText({ version }: { version: Version }) {
  const [selection, setSelection] = useState('')
  const sourceZip = version.artifacts.find(artifact => artifact.kind === 'agent_project')
  const brief = version.artifacts.find(artifact => artifact.kind === 'brief')
  const provenance = version.provenance as { generated_source_files?: { path: string }[] } | undefined
  const files = sourceZip && Array.isArray(provenance?.generated_source_files)
    ? provenance.generated_source_files.filter(item => typeof item.path === 'string' && !item.path.startsWith('audio/'))
    : []
  const artifact = selection === 'brief' ? brief : sourceZip
  const path = selection.startsWith('code:') ? selection.slice(5) : ''
  const preview = useResource<{ text: string }>(
    artifact ? `/artifacts/${encodeURIComponent(artifact.id)}/text${path ? `?member=${encodeURIComponent(path)}` : ''}` : '',
    { enabled: Boolean(artifact && selection) },
  )
  if (!brief && files.length === 0) return null
  return <div className="stack">
    <Field label="Preview project file"><select value={selection} onChange={event => setSelection(event.target.value)}>
      <option value="">Choose a file</option>
      {brief && <option value="brief">Director brief</option>}
      {files.map(item => <option key={item.path} value={`code:${item.path}`}>{item.path}</option>)}
    </select></Field>
    {selection && preview.isPending && <Loading />}
    <ErrorNotice error={preview.error} />
    {preview.data && <pre className="artifact-text">{preview.data.text}</pre>}
  </div>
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
        {current && ['awaiting_review', 'approved', 'rejected'].includes(job.status) && can(user, 'reviewer', 'approver') && <DecisionForm job={job} version={version} canRevise={can(user, 'producer')} />}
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
        <VersionText version={version} />
        <DataDetails title="Version provenance & generated source files" value={version.provenance} />
      </div>
    </Panel>}
  </>
}

function NarrationPreview({
  artifact,
  canRegenerate,
  onRegenerate,
  regenerating,
}: {
  artifact: StageArtifact
  canRegenerate?: boolean
  onRegenerate?: (sceneId: string) => void
  regenerating?: boolean
}) {
  const src = safeMedia(artifact.url)
  if (!src) return null
  const qa = artifact.details?.audio_qa
  const timingsCount = artifact.details?.word_timings?.length ?? 0
  return <article id={`artifact-${artifact.id}`} className="narration-preview stack">
    <div className="list-row">
      <div>
        <strong>{words(artifact.scene_id.replaceAll('-', ' '))}</strong>
        {artifact.speaker_id && <small> · Speaker: {words(artifact.speaker_id)}</small>}
        {artifact.provider_id && <small> · {words(artifact.provider_id)}{artifact.model_id ? ` / ${artifact.model_id}` : ''}{artifact.voice_id ? ` · ${artifact.voice_id}` : ''}</small>}
      </div>
      {canRegenerate && onRegenerate && (
        <button type="button" className="button compact" disabled={regenerating} onClick={() => onRegenerate(artifact.scene_id)}>
          <RotateCcw size={13} aria-hidden />Regenerate scene audio
        </button>
      )}
    </div>
    <audio controls preload="none" src={src} aria-label={`Narration for ${artifact.scene_id}`} />
    <small>
      Recorded {dateTime(artifact.created_at)}
      {artifact.duration_seconds !== null && artifact.duration_seconds !== undefined && ` · ${artifact.duration_seconds}s`}
      {artifact.sample_rate ? ` · ${artifact.sample_rate} Hz` : ''}
      {timingsCount > 0 ? ` · ${timingsCount} word timings (${artifact.details?.timing_source ?? 'fallback'})` : ''}
      {artifact.details?.cost_usd !== null && artifact.details?.cost_usd !== undefined ? ` · $${artifact.details.cost_usd}` : ''}
    </small>
    {qa?.warnings?.map(w => <p key={w} className="notice attention">{w}</p>)}
  </article>
}

const productionStages = [
  ['queued', 'Queue production'], ['discovering', 'Discover topic'], ['researching', 'Gather sources'], ['scripting', 'Write script and director brief'],
  ['awaiting_plan_review', 'Review creative plan'],
  ['generating', 'Author video project'], ['rendering', 'Render video'], ['qa', 'Validate video'],
  ['awaiting_review', 'Review video'],
]

function ProductionTimeline({ job, events }: { job: Job; events: JobEvent[] }) {
  const stopped = ['failed', 'blocked_external', 'blocked', 'canceled', 'cancellation_requested'].includes(job.status)
  const current = stopped ? job.resume_status ?? events.find(event => productionStages.some(([stage]) => stage === event.status))?.status
    : job.status === 'spec_validation' ? 'scripting' : job.status
  const currentIndex = productionStages.findIndex(([status]) => status === current)
  const latestStageEvent = new Map([...events].reverse().map(event => [event.status, event]))
  const usesPlanReview = job.config?.generation.review_creative_plan || current === 'awaiting_plan_review'
  return <Panel title="Production stages" className="activity-panel">
    <ol className="activity-stages">
      {productionStages.filter(([stage]) => stage !== 'awaiting_plan_review' || usesPlanReview)
        .filter(([stage]) => stage !== 'discovering' || current === stage || latestStageEvent.has(stage)
          || job.entry_mode === 'autonomous' || (job.config && !job.config.topic)).map(([stage, label]) => {
        const index = productionStages.findIndex(([status]) => status === stage)
        const evidence = latestStageEvent.get(stage)
        let state = 'waiting'
        if (stage === current) state = stopped ? job.status : stage === 'queued' || !isActive(job.status) ? job.status : 'running'
        else if (evidence && (index < currentIndex || (currentIndex < 0 && Boolean(job.versions?.length)))) state = 'completed'
        return <li key={stage}>
          <div className="activity-stage-copy"><strong>{label}</strong>
            {evidence && state !== 'waiting' && <><small>{dateTime(evidence.created_at)}</small><p>{evidence.message}</p></>}
          </div><Status value={state} />
        </li>
      })}
    </ol>
  </Panel>
}

function ContinueCodingSession({ job }: { job: Job }) {
  const [sessionId, setSessionId] = useState<string>()
  const resume = useAction((body: { additional_cents: number; operation_id?: string }) => request(`/videos/${encodeURIComponent(job.id)}/continue`, {
    method: 'POST', body,
  }))
  const sessions = job.coding_continuation?.sessions ?? []
  const selected = sessions.find(session => session.operation_id === sessionId) ?? sessions[0]
  const available = job.coding_continuation?.available_cents ?? 0
  const minimum = selected?.minimum_additional_cents ?? 1
  return <Panel title="Continue saved coding session">
    <form className="panel-body stack" onSubmit={event => {
      event.preventDefault()
      const dollars = Number(new FormData(event.currentTarget).get('additional'))
      if (selected) resume.mutate({ additional_cents: Math.round(dollars * 100), operation_id: selected.operation_id ?? undefined })
    }}>
      <p>The OpenAI session paused at its spending limit. Increasing that session limit can resume its saved work.</p>
      {selected?.operation_id && <Field label="Saved scene session">
        <select value={selected.operation_id} onChange={event => setSessionId(event.target.value)}>
          {sessions.map((session, index) => <option key={session.operation_id} value={session.operation_id ?? ''}>
            {session.scene_id || `Scene session ${index + 1}`}
          </option>)}
        </select>
      </Field>}
      {available >= minimum && selected ? <>
        <Field label="Additional authorized spend (USD)" hint={`USD ${(available / 100).toFixed(2)} remains within the approved job budget.`}>
          <input type="number" name="additional" min={(minimum / 100).toFixed(2)} max={(available / 100).toFixed(2)} step="0.01" required />
        </Field>
        <div className="actions"><button className="button primary" disabled={resume.isPending}>Authorize continuation</button></div>
      </> : <p>The remaining approved budget cannot cover the minimum increase for this session.</p>}
      <ErrorNotice error={resume.error} />
    </form>
  </Panel>
}

function PlanDecision({ job }: { job: Job }) {
  const action = useAction((body: { plan_id: string; plan_sha256: string; decision: string; feedback: string
    reference_assignments?: { scene_id: string; asset_ids: string[] }[] }) =>
    request(`/videos/${encodeURIComponent(job.id)}/creative-plan/review`, { method: 'POST', body }))
  const selected = job.config?.reference_asset_ids
  const referenceQuery = useResource<{ assets: ReferenceAsset[] }>(`/projects/${encodeURIComponent(job.project_id ?? '')}/media`, {
    enabled: job.status === 'awaiting_plan_review' && Boolean(job.project_id && selected?.length),
  })
  const assets = referenceQuery.data?.assets?.filter(asset => selected?.includes(asset.id)) ?? []
  const plan = job.creative_plan
  if (!plan || job.status !== 'awaiting_plan_review') return null
  const scenes = job.spec?.scenes ?? []
  const mayRegenerate = plan.number < (job.config?.generation.max_iterations ?? 1)
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const source = (event.nativeEvent as SubmitEvent).submitter
    const actionName = source instanceof HTMLButtonElement ? source.value : ''
    if (actionName !== 'approve' && actionName !== 'regenerate') return
    const fields = new FormData(event.currentTarget)
    const assignments = scenes.map(scene => ({
      scene_id: scene.id, asset_ids: fields.getAll(`references:${scene.id}`).map(String),
    })).filter(value => value.asset_ids.length)
    action.mutate({
      plan_id: plan.id, plan_sha256: plan.sha256, decision: actionName,
      feedback: actionName === 'regenerate' ? fieldText(fields, 'feedback') : '',
      reference_assignments: actionName === 'regenerate' && assets.length ? assignments : undefined,
    })
  }
  return <form className="stack" onSubmit={submit}>
    {mayRegenerate && <Field label="Requested changes"><textarea name="feedback" rows={3} maxLength={2000} /></Field>}
    {mayRegenerate && assets.length > 0 && <details>
      <summary>Assign references to scenes</summary>
      <p>Regenerate the plan to apply new assignments.</p>
      {scenes.map(scene => <fieldset key={scene.id}>
        <legend>{scene.purpose}</legend>
        {assets.map(asset => <label className="check" key={asset.id}>
          <input type="checkbox" value={asset.id} name={`references:${scene.id}`}
            defaultChecked={plan.reference_assignments?.find(item => item.scene_id === scene.id)?.asset_ids.includes(asset.id)} />
          {asset.label}
        </label>)}
      </fieldset>)}
    </details>}
    <ErrorNotice error={referenceQuery.error} />
    <ErrorNotice error={action.error} />
    <div className="actions">
      {mayRegenerate && <button className="button" value="regenerate" disabled={action.isPending}>Regenerate plan</button>}
      <button className="button primary" value="approve" disabled={action.isPending}>Approve plan</button>
    </div>
  </form>
}

function DeliveryVariantCard({ variant, user, accounts }: { variant: DeliveryVariant; user: Identity; accounts: Account[] }) {
  const [safeZoneOn, setSafeZoneOn] = useState(false)
  const [editingMeta, setEditingMeta] = useState(false)
  const [title, setTitle] = useState(variant.metadata.title ?? '')
  const [caption, setCaption] = useState(variant.metadata.caption ?? '')
  const [privacy, setPrivacy] = useState(variant.metadata.privacy ?? 'private')
  const keyFor = useIntentKey()

  const saveMeta = useAction(() => request(`/deliveries/${encodeURIComponent(variant.id)}/metadata`, {
    method: 'PATCH',
    body: { metadata: { title, caption, privacy } },
  }), () => setEditingMeta(false))

  const approveVar = useAction(() => request(`/deliveries/${encodeURIComponent(variant.id)}/approve`, {
    method: 'POST',
    idempotencyKey: keyFor({ op: 'approve-var', id: variant.id, media: variant.media_sha256, meta: variant.metadata_sha256 }),
    body: {
      asset_hash: variant.media_sha256,
      metadata_sha256: variant.metadata_sha256,
      account_id: variant.account_id ?? undefined,
      confirm_publish_policy: true,
      comments: `Approved ${variant.platform} ${variant.surface}`,
    },
  }))

  const publishVar = useAction(() => request(`/deliveries/${encodeURIComponent(variant.id)}/publish`, {
    method: 'POST',
    idempotencyKey: keyFor({ op: 'publish-var', id: variant.id, media: variant.media_sha256, meta: variant.metadata_sha256 }),
    body: { account_id: variant.account_id ?? undefined },
  }))

  const retryPub = useAction(() => request(`/deliveries/${encodeURIComponent(variant.id)}/retry-publish`, {
    method: 'POST',
  }))

  const sz = variant.safe_zone_rules
  const account = accounts.find(a => a.id === variant.account_id)
  const mediaSrc = safeMedia(variant.urls?.media ?? variant.preview_url)
  const dlSrc = safeMedia(variant.urls?.download ?? variant.download_url)
  const coverSrc = safeMedia((variant.urls?.cover ?? variant.cover_url) ?? undefined)
  const capSrc = safeMedia((variant.urls?.captions ?? variant.captions_url) ?? undefined)
  const latestPub = variant.publications?.[0]

  return <article className="platform-card stack">
    <div className="list-row">
      <div>
        <strong>{words(variant.platform)} {words(variant.surface)}</strong>
        <div><small>{variant.width}×{variant.height}, {variant.fps} fps, {variant.codec.toUpperCase()}, {mediaBytes(variant.file_size)}</small></div>
      </div>
      <Status value={variant.status} />
    </div>
    <div className="within-field">
      <Status value={variant.qa.passed ? 'ready' : 'failed'} />
      <small>{words(variant.adaptation_strategy)}{variant.qa.faststart ? ' · Faststart MP4' : ''}</small>
      {account && <small>· {accountName(account)}</small>}
    </div>
    {mediaSrc && <div className="safezone-stage">
      <video controls preload="metadata" poster={coverSrc} src={mediaSrc} aria-label={`${words(variant.platform)} ${words(variant.surface)} preview`} />
      {safeZoneOn && sz && <div className="safezone-overlay" aria-label="Platform safe-zone guide">
        <div
          className="safezone-overlay-box"
          style={{
            top: `${sz.top_pct ?? 10}%`,
            bottom: `${sz.bottom_pct ?? 18}%`,
            left: `${sz.left_pct ?? 6}%`,
            right: `${sz.right_pct ?? 12}%`,
          }}
        />
      </div>}
    </div>}
    {sz?.guidance && <div className="list-row">
      <label className="check"><input type="checkbox" checked={safeZoneOn} onChange={e => setSafeZoneOn(e.target.checked)} />Safe-zone overlay</label>
      <small>{sz.guidance}</small>
    </div>}
    {variant.qa.errors?.map(e => <p className="notice danger" key={e}>{e}</p>)}
    {variant.qa.warnings?.map(w => <p className="notice attention" key={w}>{w}</p>)}

    {editingMeta ? <div className="stack">
      <Field label="Target title"><input value={title} onChange={e => setTitle(e.target.value)} maxLength={100} /></Field>
      <Field label="Target caption"><textarea rows={2} value={caption} onChange={e => setCaption(e.target.value)} maxLength={2200} /></Field>
      <Field label="Privacy"><select value={privacy} onChange={e => setPrivacy(e.target.value)}>
        <option value="private">Private</option><option value="unlisted">Unlisted</option><option value="public">Public</option>
      </select></Field>
      <div className="actions">
        <button type="button" className="button compact primary" disabled={saveMeta.isPending} onClick={() => saveMeta.mutate()}>Save metadata</button>
        <button type="button" className="button compact" onClick={() => setEditingMeta(false)}>Cancel</button>
      </div>
    </div> : <div className="stack">
      <small><strong>Title:</strong> {variant.metadata.title || 'Untitled'} ({variant.metadata.privacy || 'private'})</small>
      {can(user, 'producer') && <button type="button" className="button compact" onClick={() => setEditingMeta(true)}>Edit target metadata</button>}
    </div>}

    <ErrorNotice error={saveMeta.error || approveVar.error || publishVar.error || retryPub.error} />
    <div className="actions">
      {dlSrc && <a className="button compact" href={dlSrc} download><Download size={14} aria-hidden />Download MP4</a>}
      {coverSrc && <a className="button compact" href={coverSrc} download>Cover JPG</a>}
      {capSrc && <a className="button compact" href={capSrc} download>Captions VTT</a>}
      {can(user, 'reviewer', 'approver') && variant.qa.passed && variant.status === 'ready_for_approval' && (
        <button type="button" className="button compact primary" disabled={approveVar.isPending} onClick={() => approveVar.mutate()}>
          <Check size={14} aria-hidden />Approve deliverable
        </button>
      )}
      {can(user, 'publisher') && variant.account_id && variant.status === 'approved' && (
        <button type="button" className="button compact primary" disabled={publishVar.isPending} onClick={() => publishVar.mutate()}>Publish deliverable</button>
      )}
      {can(user, 'publisher') && ['failed', 'needs_reconciliation'].includes(variant.status) && (
        <button type="button" className="button compact" disabled={retryPub.isPending} onClick={() => retryPub.mutate()}>Retry publish</button>
      )}
    </div>
    {latestPub?.status === 'needs_reconciliation' && <p className="notice attention">
      Check the connected channel for this release before attempting another upload.
    </p>}
    {latestPub?.remote_url && <small>Published: <a href={safeExternal(latestPub.remote_url)} target="_blank" rel="noreferrer">{latestPub.remote_url}</a></small>}
    <div className="checksum"><span>MP4 sha-256</span><code>{variant.media_sha256.slice(0, 16)}…</code></div>
  </article>
}

function MultiPlatformDeliveries({
  jobId,
  deliveries,
  user,
  accounts,
}: {
  jobId: string
  deliveries: JobDeliveriesResponse
  user: Identity
  accounts: Account[]
}) {
  const keyFor = useIntentKey()
  const activeSet = deliveries.delivery_sets?.[0]
  const approveSet = useAction(() => request(`/delivery-sets/${encodeURIComponent(activeSet?.id ?? '')}/approve`, {
    method: 'POST',
    idempotencyKey: keyFor({ op: 'approve-set', id: activeSet?.id, sha: activeSet?.manifest_sha256 }),
    body: { confirm_publish_policy: true, comments: `Batch approval for ${jobId}` },
  }))
  const variantList = Array.isArray(deliveries.variants) ? deliveries.variants : []
  if (!variantList.length) return null
  const approvable = variantList.some(v => v.status === 'ready_for_approval' && v.account_id && v.qa?.passed)
  return <Panel
    title="Output deliverables & platform readiness"
    actions={activeSet && can(user, 'reviewer', 'approver') && approvable ? (
      <button type="button" className="button compact primary" disabled={approveSet.isPending} onClick={() => approveSet.mutate()}>
        <Check size={14} aria-hidden />Approve all ready targets
      </button>
    ) : undefined}
  >
    <div className="panel-body stack">
      {deliveries.output_plan && (
        <small>
          Plan efficiency: {deliveries.output_plan.plan.target_count} destination targets served by {deliveries.output_plan.plan.unique_render_count} unique render(s)
          {deliveries.output_plan.plan.reused_renders_count > 0 ? ` (${deliveries.output_plan.plan.reused_renders_count} shared without re-encoding).` : '.'}
        </small>
      )}
      <ErrorNotice error={approveSet.error} />
      <div className="deliveries-grid">
        {deliveries.variants.map(v => <DeliveryVariantCard key={v.id} variant={v} user={user} accounts={accounts} />)}
      </div>
    </div>
  </Panel>
}

export function JobPage({ user }: { user: Identity }) {
  const { id = '' } = useParams()
  const { hash } = useLocation()
  const [params, setParams] = useSearchParams()
  const path = `/videos/${encodeURIComponent(id)}`
  const job = useResource<Job>(path, { poll: 4000 })
  const events = useResource<JobEvent[]>(`${path}/events`, { poll: 3000 })
  const deliveries = useResource<JobDeliveriesResponse>(`${path}/deliveries`, { poll: 5000 })
  const recovery = useAction(() => request(`/jobs/${encodeURIComponent(id)}/deliveries/recover`, { method: 'POST' }))
  const publishAccounts = useResource<Account[]>('/publish-accounts')
  const [live, setLive] = useState<{ path: string; connected: boolean; events: JobEvent[] }>({ path: '', connected: false, events: [] })
  const keyFor = useIntentKey()
  const action = useAction((operation: 'retry' | 'cancel') => request(`${path}/${operation}`, { method: 'POST', idempotencyKey: keyFor({ id, operation }) }))
  const regenAudio = useAction((sceneId: string) => request(`${path}/narration/regenerate`, {
    method: 'POST',
    body: { scope: 'scene', scene_ids: [sceneId] },
    idempotencyKey: keyFor({ id, sceneId, kind: 'narration-regen' }),
  }))
  const value = job.data
  const isLangGraph = Boolean((value?.applied as { execution?: { workflow_engine?: string } } | undefined)?.execution?.workflow_engine === 'langgraph_v1')
  const productionRun = useResource<ProductionRunSummary | null>(`${path}/production-run`, { enabled: isLangGraph, poll: 4000 })
  const regenScene = useAction(({ sceneId, versionId }: { sceneId: string; versionId: string }) => request(`${path}/scenes/${encodeURIComponent(sceneId)}/regenerate`, {
    method: 'POST', body: { reason: 'User requested selective scene regeneration', expected_base_version_id: versionId },
  }))
  const narration = value?.stage_artifacts ?? []
  const hasLinkedNarration = narration.some(artifact => hash === `#artifact-${artifact.id}`)
  useEffect(() => {
    if (hasLinkedNarration) document.getElementById(hash.slice(1))?.scrollIntoView({ block: 'center' })
  }, [hasLinkedNarration, hash])
  const active = value ? isActive(value.status) : false
  const budgetPaused = Boolean(value?.coding_continuation)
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
  const selectedVersion = params.get('version')
  const version = selectedVersion ? versions.find(item => item.id === selectedVersion) : activeVersion
  const setVersion = (id: string) => setParams(previous => {
    const next = new URLSearchParams(previous)
    next.set('version', id)
    return next
  }, { replace: true, preventScrollReset: true })
  const demo = value?.stage2_model === 'demo-fixture'
  const evidence = value?.applied as {
    reference_observations?: { asset_id: string; role: string }[]
    reference_delivery?: { creative?: { assets: { asset_id: string; representation: string; reason?: string }[] }; coding?: { provider: string } }
    skills_manifest?: { state: string; skills: { id: string; name: string; version: string; state?: string }[] }
  } | undefined
  useEffect(() => {
    if (hash === '#version-review' && version) document.getElementById('version-review')?.scrollIntoView({ block: 'start' })
  }, [hash, version?.id])
  return <>
    <Link className="back-link" to={value?.project_id ? `/projects/${encodeURIComponent(value.project_id)}` : '/jobs'}>
      <ArrowLeft size={15} aria-hidden />{value?.project_id ? 'Project videos' : 'Jobs'}
    </Link>
    {job.isPending && <Loading />}
    <ErrorNotice error={job.error || action.error} />
    {value && <>
      <Heading title={value.title || value.topic || 'Video job'} description={`${words(value.entry_mode)} production`}
        actions={<><Status value={value.status} />{can(user, 'producer') && <>
          {value.config && <Link className="button" to={value.project_id ?
            `/create?project=${encodeURIComponent(value.project_id)}` : '/create'} state={{ config: {
            ...value.config, topic: version ? undefined : value.topic,
            stage3: { ...value.config.stage3, destination_account_ids: [] },
          } }}>{version ? 'Reuse settings' : 'Edit settings for a new job'}</Link>}
          {(isActive(value.status) || value.status === 'awaiting_plan_review') && value.status !== 'cancellation_requested' && <button type="button" className="button" disabled={action.isPending} onClick={() => action.mutate('cancel')}><Square size={15} aria-hidden />Request cancellation</button>}
          {!budgetPaused && ['failed', 'blocked_external', 'blocked'].includes(value.status) && <button type="button" className="button" disabled={action.isPending} onClick={() => action.mutate('retry')}><RotateCcw size={15} aria-hidden />Retry job</button>}
        </>}</>} />
      <div className="stack">
        {demo && <p className="notice attention" role="note">Demo / seeded local artifact. This video was rendered locally from the demo project.</p>}
        <ErrorNotice error={value.error} />
        {action.isSuccess && <p className="notice good" role="status">Production request accepted. See the current state below.</p>}
        {value.status === 'awaiting_plan_review' && <p className="notice attention">The creative plan is ready. <a href="#creative-plan">Open it to approve or request changes.</a></p>}
        {value.status === 'awaiting_review' && version && <p className="notice good">Video is ready. <a href="#version-review">Open the preview and review its checks.</a></p>}
        {value.status === 'blocked_external' && <p className="notice attention">Production paused at an external dependency. Resolve the issue above before retrying.</p>}
        {budgetPaused && can(user, 'producer') && <ContinueCodingSession job={value} />}
        <ProductionTimeline job={value} events={visibleEvents} />
        {isLangGraph && productionRun.data && (
          <Panel title="Specialist team activity" actions={<Status value={productionRun.data.run.status} />}>
            <div className="panel-body stack">
              <div className="list-row">
                <small>Engine: {productionRun.data.run.workflow_engine} · Graph v{productionRun.data.run.graph_version}{productionRun.data.run.current_node ? ` · Step: ${words(productionRun.data.run.current_node)}` : ''}</small>
              </div>
              <ErrorNotice error={regenScene.error} />
              {productionRun.data.agent_runs.length > 0 && (
                <ol className="activity-stages">
                  {productionRun.data.agent_runs.map(ar => (
                    <li key={ar.id}>
                      <div className="activity-stage-copy">
                        <strong>{words(ar.agent_id)}{ar.scene_id ? ` (${ar.scene_id})` : ''}</strong>
                        <small>
                          {ar.provider ? `${words(ar.provider)}${ar.model ? ` / ${ar.model}` : ''}` : 'Deterministic coordinator'}
                          {ar.latency_ms != null ? ` · ${ar.latency_ms} ms` : ''}
                          {ar.actual_cost_usd != null ? ` · $${ar.actual_cost_usd.toFixed(4)}` : ''}
                        </small>
                        {ar.error?.message && <p>{ar.error.message}</p>}
                      </div>
                      <Status value={ar.status} />
                    </li>
                  ))}
                </ol>
              )}
              {productionRun.data.creative_artifacts.length > 0 && (
                <details className="data-details">
                  <summary>Production bible &amp; specialist artifacts ({productionRun.data.creative_artifacts.length})</summary>
                  <div className="stack">
                    {productionRun.data.creative_artifacts.map(art => (
                      <DataDetails key={art.id} title={`${words(art.artifact_type)} v${art.version_number} (${words(art.producer_agent)}${art.scene_id ? ` · ${art.scene_id}` : ''})`} value={art.payload} />
                    ))}
                  </div>
                </details>
              )}
              {productionRun.data.scene_tasks.length > 0 && (
                <details className="data-details" open>
                  <summary>Scene production tasks ({productionRun.data.scene_tasks.length})</summary>
                  <div className="stack">
                    {Array.from(new Set(productionRun.data.scene_tasks.map(t => t.scene_id))).map(sceneId => {
                      const tasksForScene = productionRun.data!.scene_tasks.filter(t => t.scene_id === sceneId)
                      return (
                        <div key={sceneId} className="list-row">
                          <div>
                            <strong>{sceneId}</strong>
                            <small> · {tasksForScene.map(t => `${t.stage}: ${t.status}`).join(' · ')}</small>
                          </div>
                          {can(user, 'producer') && ['awaiting_review', 'approved', 'rejected'].includes(value.status)
                            && version && version.id === value.active_version_id && version.provenance?.production_run_id === productionRun.data?.run.id
                            && productionRun.data?.run.status === 'completed' && (
                            <button type="button" className="button compact" disabled={regenScene.isPending} onClick={() => regenScene.mutate({ sceneId, versionId: version.id })}>
                              <RotateCcw size={13} aria-hidden />Regenerate scene
                            </button>
                          )}
                        </div>
                      )
                    })}
                  </div>
                </details>
              )}
            </div>
          </Panel>
        )}
        <Panel title="Production details" actions={versions.length > 0 && <select aria-label="Artifact version" value={version?.id ?? ''} onChange={event => setVersion(event.target.value)}>
          {versions.map(item => <option key={item.id} value={item.id}>Version {item.number}{item.id === value.active_version_id ? ' (current)' : ''}</option>)}
        </select>}>
          <div className="panel-body">
            <dl className="detail-grid"><div><dt>Research provider</dt><dd>{value.stage1_provider ? words(value.stage1_provider) : 'Unresolved'}</dd>{value.stage1_model && <small>{value.stage1_model}</small>}</div>
              <div><dt>Production provider</dt><dd>{value.stage2_provider ? words(value.stage2_provider) : 'Unresolved'}</dd>{value.stage2_model && <small>{value.stage2_model}</small>}</div>
              <div><dt>Recorded spend</dt><dd>{amount(recordedSpend(value.usage))}</dd></div>
              <div><dt>Job cap</dt><dd>{amount(value.config?.generation.max_cost)}</dd></div></dl>
          </div>
        </Panel>
        {(evidence?.reference_observations?.length || evidence?.skills_manifest) && <Panel title="Creative inputs">
          <div className="panel-body stack">
            {evidence.reference_observations?.map(reference => {
              const sent = evidence.reference_delivery?.creative?.assets.find(asset => asset.asset_id === reference.asset_id)
              return <div className="list-row" key={reference.asset_id}>
                <strong>{words(reference.role)} reference</strong>
                <span>{sent ? sent.representation === 'image' ? 'Still image supplied to the creative model' : 'Text observations supplied' : 'Saved for creative planning'}</span>
              </div>
            })}
            {evidence.reference_delivery?.coding && <p>The coding agent received text observations.</p>}
            {evidence.skills_manifest?.skills.map(skill => <div className="list-row" key={skill.id}>
              <strong>{skill.name} <small>v{skill.version}</small></strong>
              <span>{skill.state === 'blocked_review' ? 'Original installed · Agent use blocked by security review'
                : evidence.skills_manifest?.state === 'supplied' ? 'Guidance supplied to the coding agent' : 'Selected for coding'}</span>
            </div>)}
          </div>
        </Panel>}
        <div id="version-review">{version ? <VideoVersion key={version.id} job={value} version={version} user={user} /> : <Panel title="Video preview">
          {selectedVersion ? <Empty title="Requested version is unavailable" description="Select a version from Production details to continue." /> :
          <Empty title="No rendered version yet" description="The player will open when the worker stores a validated MP4." action={<Film size={16} aria-hidden />} />
          }
        </Panel>}</div>
        {version && deliveries.data && (deliveries.data.materialization?.status === 'failed' ||
          ['pending', 'dispatching'].includes(deliveries.data.materialization?.status ?? '') ||
          (Array.isArray(deliveries.data.variants) && deliveries.data.variants.length === 0)) && <Panel title="Delivery preparation">
          <div className="panel-body stack">
            <ErrorNotice error={recovery.error} />
            {deliveries.data.materialization?.error && <p className="notice attention">{deliveries.data.materialization.error.message}</p>}
            {['pending', 'dispatching'].includes(deliveries.data.materialization?.status ?? '') ? (
              <p role="status">Preparing delivery variants from the saved source.</p>
            ) : can(user, 'producer') && (
              <button type="button" className="button" disabled={recovery.isPending} onClick={() => recovery.mutate()}>Prepare missing deliveries</button>
            )}
          </div>
        </Panel>}
        {Array.isArray(deliveries.data?.variants) && deliveries.data.variants.length > 0 && (
          <MultiPlatformDeliveries
            jobId={value.id}
            deliveries={deliveries.data}
            user={user}
            accounts={publishAccounts.data ?? []}
          />
        )}
        {value.project_id && <HybridEditorPanel projectId={value.project_id} jobId={value.id} canProduce={can(user, 'producer')} />}
        {value.project_id && <DirectVideoGeneratorPanel projectId={value.project_id} jobId={value.id} canProduce={can(user, 'producer')} />}
        {narration.length > 0 && <Panel title="Narration previews">
          <div className="panel-body stack">
            <ErrorNotice error={regenAudio.error} />
            {regenAudio.isSuccess && <p className="notice good" role="status">Targeted narration regenerated.</p>}
            {narration.filter(artifact => artifact.current).map(artifact => (
              <NarrationPreview
                key={artifact.id}
                artifact={artifact}
                canRegenerate={can(user, 'producer') && !active}
                onRegenerate={sceneId => regenAudio.mutate(sceneId)}
                regenerating={regenAudio.isPending}
              />
            ))}
            {narration.some(artifact => !artifact.current) && <details className="data-details" open={hasLinkedNarration || undefined}>
              <summary>Earlier narration checkpoints</summary>
              {narration.filter(artifact => !artifact.current).map(artifact => <NarrationPreview key={artifact.id} artifact={artifact} />)}
            </details>}
          </div>
        </Panel>}
        {value.spec && <div id="creative-plan"><Panel title={value.creative_plan ? 'Creative plan' : 'Saved script'}><div className="panel-body stack">
          {value.spec.hook && <p>{value.spec.hook}</p>}
          {value.spec.scenes.map(scene => <article key={scene.id} className="evidence">
            <strong>{scene.purpose}</strong> <small>{timestamp(scene.start_seconds)} to {timestamp(scene.end_seconds)}</small>
            {scene.visual_direction && <p>{scene.visual_direction}</p>}
            {scene.camera && <p>Camera {scene.camera}</p>}
            {scene.animation && <p>Motion {scene.animation}</p>}
            {scene.transition && <p>Transition {scene.transition}</p>}
            {scene.music_cue && <p>Music {scene.music_cue}</p>}
            {scene.sfx?.length ? <p>Sound cues {scene.sfx.join(', ')}</p> : null}
            {scene.narration && <p>{scene.narration}</p>}
          </article>)}
          {value.creative_plan?.script_review && <section>
            <h3>Independent script review</h3>
            {!value.creative_plan.script_review.script_notes.length && <p>The reviewer raised no concerns.</p>}
            {value.creative_plan.script_review.script_notes.map((note, i) => <div key={i}>
              <strong>{note.scene_id} · {note.criterion}</strong>
              <p>{note.problem}</p><p>Suggested change · {note.repair}</p>
            </div>)}
          </section>}
          {can(user, 'producer') && <PlanDecision key={value.creative_plan?.id} job={value} />}
          {value.brief && <details className="data-details"><summary>Saved director brief</summary>
            <pre className="artifact-text">{value.brief}</pre>
          </details>}
        </div></Panel></div>}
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
          <DataDetails title="Production identifiers" value={{ job_id: value.id, remote_session: value.remote_id, created_at: value.created_at, updated_at: value.updated_at }} />
          <DataDetails title="Research dossier" value={value.research} />
          <DataDetails title="Requested production settings" value={value.config} />
          <DataDetails title="Applied production settings" value={value.applied} />
          <DataDetails title="Recorded usage and costs" value={value.usage} />
        </div></Panel>
      </div>
    </>}
  </>
}
