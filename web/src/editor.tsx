import { Film, History, Play, RotateCcw, Sparkles, Wand2 } from 'lucide-react'
import { useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { request, safeMedia } from './api'
import type { EditSession, ReferenceAsset, TimelineClip, TimelineRevision, VideoGenOperation, VideoGenProvider } from './api'
import { DataDetails, dateTime, Empty, ErrorNotice, Field, fieldNumber, fieldText, Loading, Panel, Status, useAction, useIntentKey, useResource, words } from './ui'

const dollars = new Intl.NumberFormat(undefined, { style: 'currency', currency: 'USD', minimumFractionDigits: 2, maximumFractionDigits: 4 })

export function DirectVideoGeneratorPanel({
  projectId,
  jobId,
  canProduce,
}: {
  projectId: string
  jobId?: string
  canProduce: boolean
}) {
  const keyFor = useIntentKey()
  const providersQuery = useResource<VideoGenProvider[]>('/video-generation/providers')
  const opsQuery = useResource<VideoGenOperation[]>(`/video-generation/operations?project_id=${encodeURIComponent(projectId)}`, { poll: 5000 })
  const mediaQuery = useResource<{ assets: ReferenceAsset[] }>(`/projects/${encodeURIComponent(projectId)}/media`)

  const providers = providersQuery.data ?? []
  const [providerId, setProviderId] = useState('gemini_omni')
  const selectedProvider = providers.find(p => p.provider_id === providerId) ?? providers[0]
  const models = selectedProvider?.models ?? []
  const [modelId, setModelId] = useState('')
  const activeModel = models.find(m => m.model_id === modelId) ?? models[0]
  const [operationType, setOperationType] = useState('')
  const activeOpType = activeModel?.operations.includes(operationType) ? operationType : (activeModel?.operations[0] ?? 'text_to_video')

  const createOp = useAction((body: Record<string, unknown>) =>
    request<VideoGenOperation>('/video-generation/operations', { method: 'POST', body, idempotencyKey: keyFor(body) }))
  const authorizeOp = useAction((id: string) => request(`/video-generation/operations/${encodeURIComponent(id)}/authorize`, { method: 'POST' }))
  const pollOp = useAction((id: string) => request(`/video-generation/operations/${encodeURIComponent(id)}/poll`, { method: 'POST' }))
  const cancelOp = useAction((id: string) => request(`/video-generation/operations/${encodeURIComponent(id)}/cancel`, { method: 'POST' }))

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!selectedProvider || !activeModel) return
    const form = new FormData(event.currentTarget)
    createOp.mutate({
      project_id: projectId,
      ...(jobId ? { job_id: jobId } : {}),
      provider_id: selectedProvider.provider_id,
      model_id: activeModel.model_id,
      operation_type: activeOpType,
      prompt: fieldText(form, 'prompt'),
      duration_seconds: fieldNumber(form, 'duration_seconds') || activeModel.durations_seconds[0],
      aspect_ratio: fieldText(form, 'aspect_ratio') || activeModel.aspect_ratios[0],
      resolution: fieldText(form, 'resolution') || activeModel.resolutions[0],
      reference_asset_ids: form.getAll('ref_asset').map(String),
      confirm_budget: form.has('confirm_budget'),
    })
  }

  const assets = mediaQuery.data?.assets ?? []
  const ops = opsQuery.data ?? []

  return <Panel title="Direct AI video generation">
    <div className="panel-body stack">
      <ErrorNotice error={providersQuery.error || opsQuery.error || createOp.error || authorizeOp.error || pollOp.error || cancelOp.error} />
      {canProduce && selectedProvider && activeModel && <form className="stack" onSubmit={submit}>
        <div className="form-grid">
          <Field label="Video provider">
            <select value={selectedProvider.provider_id} onChange={e => { setProviderId(e.target.value); setModelId('') }}>
              {providers.map(p => <option key={p.provider_id} value={p.provider_id}>{p.label} ({words(p.status)})</option>)}
            </select>
          </Field>
          <Field label="Model" hint={activeModel.notes}>
            <select value={activeModel.model_id} onChange={e => setModelId(e.target.value)}>
              {models.map(m => <option key={m.model_id} value={m.model_id}>{m.label}</option>)}
            </select>
          </Field>
          <Field label="Operation">
            <select value={activeOpType} onChange={e => setOperationType(e.target.value)}>
              {activeModel.operations.map(op => <option key={op} value={op}>{words(op)}</option>)}
            </select>
          </Field>
          <Field label="Duration">
            <select name="duration_seconds" defaultValue={activeModel.durations_seconds[0]}>
              {activeModel.durations_seconds.map(d => <option key={d} value={d}>{d} seconds</option>)}
            </select>
          </Field>
          <Field label="Aspect ratio">
            <select name="aspect_ratio" defaultValue={activeModel.aspect_ratios[0]}>
              {activeModel.aspect_ratios.map(r => <option key={r} value={r}>{r}</option>)}
            </select>
          </Field>
          <Field label="Resolution">
            <select name="resolution" defaultValue={activeModel.resolutions[0]}>
              {activeModel.resolutions.map(res => <option key={res} value={res}>{res}</option>)}
            </select>
          </Field>
        </div>
        <Field label="Visual generation prompt">
          <textarea name="prompt" rows={2} required maxLength={4000} placeholder="Describe the shot, camera movement, lighting, and action." />
        </Field>
        {assets.length > 0 && activeModel.max_references > 0 && <details className="data-details">
          <summary>Attach project references (up to {activeModel.max_references})</summary>
          {assets.map(a => <label className="check" key={a.id}>
            <input type="checkbox" name="ref_asset" value={a.id} disabled={a.rights !== 'authorized_reuse'} />
            {a.label} ({a.rights === 'authorized_reuse' ? words(a.role) : 'inspiration only'})
          </label>)}
        </details>}
        <label className="check">
          <input type="checkbox" name="confirm_budget" />Authorize estimated generation spend immediately
        </label>
        <div className="actions">
          <button className="button primary compact" disabled={createOp.isPending}>
            <Film size={15} aria-hidden />{createOp.isPending ? 'Submitting…' : 'Generate clip'}
          </button>
        </div>
      </form>}

      {ops.length > 0 && <div className="stack">
        <strong>Generated clip operations</strong>
        {ops.map(op => <article className="evidence stack" key={op.id}>
          <div className="list-row">
            <div>
              <strong>{words(op.provider_id)} · {op.model_id}</strong>
              <small> · {words(op.operation_type)} · {op.estimated_cost_usd != null ? `${dollars.format(op.estimated_cost_usd)} est.` : 'Cost unpriced'}</small>
            </div>
            <Status value={op.state} />
          </div>
          {typeof op.request_snapshot?.prompt === 'string' && <p>{op.request_snapshot.prompt}</p>}
          {op.error?.message && <ErrorNotice error={op.error.message} />}
          <div className="actions">
            {op.state === 'awaiting_budget_authorization' && canProduce && (
              <button type="button" className="button primary compact" disabled={authorizeOp.isPending} onClick={() => authorizeOp.mutate(op.id)}>
                Authorize &amp; submit
              </button>
            )}
            {canProduce && ['submitted', 'queued_externally', 'running', 'reconciliation_required'].includes(op.state) && (
              <button type="button" className="button compact" disabled={pollOp.isPending} onClick={() => pollOp.mutate(op.id)}>
                Refresh status
              </button>
            )}
            {!['artifact_ready', 'failed', 'canceled', 'expired', 'dispatching'].includes(op.state)
              && (op.state !== 'reconciliation_required' || op.remote_operation_id) && canProduce && (
              <button type="button" className="button compact" disabled={cancelOp.isPending} onClick={() => cancelOp.mutate(op.id)}>
                Cancel
              </button>
            )}
          </div>
          {op.state === 'artifact_ready' && op.media_url && (
            <video src={safeMedia(op.media_url)} controls preload="metadata" playsInline aria-label={`Generated clip ${op.id}`} style={{ maxWidth: 280, borderRadius: 8 }} />
          )}
        </article>)}
      </div>}
    </div>
  </Panel>
}

function frameTime(frame: number, fps: number) {
  const seconds = Math.floor(frame / fps)
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}+${String(frame % fps).padStart(2, '0')}`
}

function TimelineWorkspace({ revision, selected, selectClip, references }: {
  revision: TimelineRevision; selected: string; selectClip: (id: string) => void; references: ReferenceAsset[]
}) {
  const media = useRef<HTMLVideoElement>(null)
  const [frame, setFrame] = useState(0)
  const [mediaError, setMediaError] = useState(false)
  const [zoom, setZoom] = useState(1)
  const fps = revision.timebase_fps
  const total = revision.total_frames
  const tracks = revision.timeline.tracks.filter(track => track.clips.length)
  const cues = revision.timeline.captions.enabled ? revision.timeline.captions.cues : []
  const currentClip = tracks.flatMap(track => track.clips).find(clip => clip.id === selected)
  const videoUrl = safeMedia(revision.video_url ?? undefined)
  const clamp = (value: number) => Math.min(Math.max(0, total - 1), Math.max(0, value))
  const seek = (target: number) => {
    const next = clamp(target)
    setFrame(next)
    if (media.current?.readyState) media.current.currentTime = next / fps
  }
  const pick = (clip: TimelineClip) => { selectClip(clip.id); seek(clip.start_frame) }
  const position = (value: number) => `${(value / Math.max(1, total)) * 100}%`
  const rulerStep = Math.max(1, Math.ceil(total / fps / 9)) * fps
  const ruler = Array.from({ length: Math.ceil(total / rulerStep) }, (_, index) => index * rulerStep)
  const update = () => {
    if (media.current) setFrame(clamp(Math.floor(media.current.currentTime * fps + 0.001)))
  }
  return <>
    <div className="editor-desk">
      <section className="editor-rail" aria-label="Scenes and references">
        <h3>Scenes</h3>
        {tracks.filter(track => track.kind === 'video').flatMap(track => track.clips).map(clip =>
          <button className="editor-scene" key={clip.id} type="button" aria-pressed={clip.id === selected} onClick={() => pick(clip)}>
            <span>{clip.label || clip.id}</span><small>{frameTime(clip.start_frame, fps)}</small>
          </button>)}
        {references.length > 0 && <details className="data-details"><summary>Project references ({references.length})</summary>
          <ul>{references.map(asset => <li key={asset.id}><a href={safeMedia(asset.url)} target="_blank" rel="noreferrer">{asset.label}</a></li>)}</ul>
        </details>}
      </section>
      <div className="editor-stage">
        {videoUrl && !mediaError ? <video ref={media} src={videoUrl} poster={safeMedia(revision.thumbnail_url ?? undefined)} controls playsInline preload="metadata"
          aria-label={`Timeline version ${revision.version_number}`} onTimeUpdate={update} onSeeked={update}
          onLoadedMetadata={event => { if (frame > 0) event.currentTarget.currentTime = frame / fps }}
          onError={() => setMediaError(true)}>
          {revision.captions_url && <track kind="captions" src={safeMedia(revision.captions_url)} label="Captions" />}
        </video> : <p role={mediaError ? 'alert' : undefined}>{mediaError ? 'This video could not be loaded. Reload the player or download the MP4.' : 'Render this timeline to preview it.'}</p>}
        {mediaError && <button className="button compact" type="button" onClick={() => setMediaError(false)}>Reload player</button>}
        <div className="editor-transport">
          <button type="button" className="button compact" disabled={!videoUrl || mediaError}
            aria-label="Previous frame" onClick={() => { media.current?.pause(); seek(frame - 1) }}>−1 frame</button>
          <output aria-label="Current frame">{frameTime(frame, fps)} / {frameTime(total, fps)}</output>
          <button type="button" className="button compact" disabled={!videoUrl || mediaError}
            aria-label="Next frame" onClick={() => { media.current?.pause(); seek(frame + 1) }}>+1 frame</button>
        </div>
      </div>
      <section className="editor-rail" aria-label="Clip inspector">
        <h3>Inspector</h3>
        {currentClip ? <>
          <strong>{currentClip.label || currentClip.id}</strong>
          <dl className="editor-clip-data">
            <div><dt>Type</dt><dd>{words(currentClip.clip_type)}</dd></div>
            <div><dt>Starts at frame</dt><dd>{currentClip.start_frame}</dd></div>
            <div><dt>Duration</dt><dd>{currentClip.duration_frames} frames</dd></div>
            {currentClip.scene_id && <div><dt>Scene</dt><dd>{currentClip.scene_id}</dd></div>}
          </dl>
        </> : <p className="muted">Select a clip to inspect its timing and source.</p>}
      </section>
    </div>
    <section className="frame-editor" aria-label="Frame timeline">
      <header className="list-row"><h3>Timeline</h3>
        <label className="actions">Zoom <select value={zoom} onChange={event => setZoom(Number(event.target.value))}>
          <option value={1}>Fit</option><option value={2}>2×</option><option value={4}>4×</option>
        </select></label>
      </header>
      <input type="range" min={0} max={Math.max(0, total - 1)} value={frame} aria-label="Seek timeline"
        aria-valuetext={`Frame ${frame} of ${total}, ${frameTime(frame, fps)}`}
        onChange={event => seek(Number(event.target.value))} />
      <div className="editor-scroll">
        <div className="editor-tracks" style={{ width: `${zoom * 100}%` }}>
          <div className="editor-track"><span>Time</span><div className="editor-ruler">
            {ruler.map(tick => <span key={tick} style={{ left: position(tick) }}>{frameTime(tick, fps)}</span>)}
          </div></div>
          {tracks.map(track => <div className="editor-track" key={track.id}>
            <span>{track.label}</span><div className="editor-track-lane" data-kind={track.kind}>
              {track.clips.map(clip => <button key={clip.id} type="button" className="editor-clip"
                style={{ left: position(clip.start_frame), width: position(clip.duration_frames) }}
                aria-label={`Seek to ${clip.label || clip.id}, frame ${clip.start_frame}`}
                aria-pressed={clip.id === selected} onClick={() => pick(clip)}>{clip.label || clip.id}</button>)}
            </div>
          </div>)}
          {cues.length > 0 && <div className="editor-track"><span>Captions</span>
            <div className="editor-track-lane" data-kind="captions">
              {cues.map(cue => <button key={cue.id} type="button" className="editor-clip"
                style={{ left: position(cue.start_frame), width: position(cue.end_frame - cue.start_frame) }}
                aria-label={`Seek to caption ${cue.text}`} onClick={() => seek(cue.start_frame)}>{cue.text}</button>)}
            </div>
          </div>}
          <div className="editor-playhead-lane" aria-hidden="true"><i style={{ left: position(frame) }} /></div>
        </div>
      </div>
    </section>
  </>
}

export function HybridEditorPanel({
  projectId,
  jobId,
  canProduce,
}: {
  projectId: string
  jobId?: string
  canProduce: boolean
}) {
  const timelinesQuery = useResource<TimelineRevision[]>(`/projects/${encodeURIComponent(projectId)}/timelines`, { poll: 6000 })
  const editsQuery = useResource<EditSession[]>(`/projects/${encodeURIComponent(projectId)}/edits`, { poll: 6000 })
  const mediaQuery = useResource<{ assets: ReferenceAsset[] }>(`/projects/${encodeURIComponent(projectId)}/media`)
  const revisions = (timelinesQuery.data ?? []).filter(r => !jobId || r.job_id === jobId)
  const [params, setParams] = useSearchParams()
  const selectedId = params.get('revision')
  const setSelectedId = (id: string) => {
    setParams(previous => {
      const next = new URLSearchParams(previous)
      next.set('revision', id)
      return next
    }, { preventScrollReset: true })
    setTargetClipId('')
  }
  const [compareId, setCompareId] = useState('')
  const [targetClipId, setTargetClipId] = useState('')
  const [instruction, setInstruction] = useState('')
  const [confirmedPlanId, setConfirmedPlanId] = useState('')
  const [useModel, setUseModel] = useState(false)
  const [useEditingGraph, setUseEditingGraph] = useState(false)

  const current = revisions.find(r => r.id === selectedId) ?? revisions[0]
  const compareTarget = revisions.find(r => r.id === compareId && r.id !== current?.id)
    ?? revisions.find(r => r.id === current?.parent_revision_id)
    ?? revisions.find(r => current && r.version_number === current.version_number - 1)

  const initTimeline = useAction(() => request<TimelineRevision>('/timelines', {
    method: 'POST',
    body: { project_id: projectId, job_id: jobId },
  }), rev => setSelectedId(rev.id))

  const renderTimeline = useAction((id: string) => request<TimelineRevision>(`/timelines/${encodeURIComponent(id)}/render`, {
    method: 'POST',
  }))

  const restoreTimeline = useAction((id: string) => request<TimelineRevision>(`/timelines/${encodeURIComponent(id)}/restore`, {
    method: 'POST',
  }), rev => setSelectedId(rev.id))

  const planEdit = useAction(async (body: { instruction: string; target_clip_id?: string; use_llm: boolean }) => {
    const path = `/timelines/${encodeURIComponent(current!.id)}/edit`
    if (!useEditingGraph) return request<EditSession>(`${path}/plan`, { method: 'POST', body })
    const result = await request<{ edit: EditSession }>(`${path}/graph`, {
      method: 'POST', body: { ...body, preview_only: true },
    })
    return result.edit
  },
  undefined, { pending: 'Planning the edit…', success: 'Edit plan ready to review.' })

  const executeEdit = useAction((editId: string) =>
    request<{ edit: EditSession; revision: TimelineRevision | null }>(`/edit-sessions/${encodeURIComponent(editId)}/execute`, {
      method: 'POST',
      body: { expected_base_revision_id: current?.id, confirm_budget: confirmedPlanId === editId },
    }), res => {
    if (res.revision) setSelectedId(res.revision.id)
    setInstruction('')
  }, { pending: 'Applying the edit…', success: 'Edit request saved.' })

  const clips = current?.timeline.tracks.flatMap(track => track.clips) ?? []
  const selectedClip = clips.some(clip => clip.id === targetClipId) ? targetClipId : ''
  const videoClips = current?.timeline.tracks.filter(track => track.kind === 'video').flatMap(track => track.clips) ?? []
  const target = videoClips.some(clip => clip.id === targetClipId) ? targetClipId : ''
  const savedPlan = editsQuery.data?.find(edit => edit.id === planEdit.data?.id)
  const lastExecution = executeEdit.data?.edit
  const observedEdit = editsQuery.data?.find(edit => edit.id === lastExecution?.id && edit.status !== 'planned') ?? lastExecution
  const executingEdit = editsQuery.data?.find(edit => edit.base_revision_id === current?.id && edit.status === 'executing')
    ?? (observedEdit?.base_revision_id === current?.id && observedEdit?.status === 'executing' ? observedEdit : undefined)
  const nextPlan = planEdit.data && planEdit.data.base_revision_id === current?.id && (!savedPlan || savedPlan.status === 'planned')
    ? planEdit.data : editsQuery.data?.find(e => e.base_revision_id === current?.id && e.status === 'planned')
  const pendingEdit = nextPlan?.id === observedEdit?.id ? undefined : nextPlan
  const finishedEdit = observedEdit ?? editsQuery.data?.find(edit => edit.base_revision_id === current?.id && edit.status === 'failed')
  const paidEdit = (pendingEdit?.estimated_cost_usd ?? 0) > 0
  const isLatest = current?.id === revisions[0]?.id
  const creativeQa = current?.result_metadata?.qa?.creative_qa as {
    measured_findings?: { dimension: string; status: string; detail: string }[]
    repair_suggestions?: { op: string; reason: string; instruction: string }[]
  } | undefined

  return <Panel title="AI agent video editor & hybrid timeline" className="editor-panel" actions={revisions.length > 0 && (
    <select aria-label="Timeline version" value={current?.id ?? ''} onChange={e => setSelectedId(e.target.value)}>
      {revisions.map(r => <option key={r.id} value={r.id}>Timeline v{r.version_number} ({words(r.status)})</option>)}
    </select>
  )}>
    <div className="panel-body stack">
      {timelinesQuery.isPending && <Loading />}
      <ErrorNotice error={timelinesQuery.error || editsQuery.error || initTimeline.error || renderTimeline.error || restoreTimeline.error || planEdit.error || executeEdit.error} />
      {!current ? (
        <Empty
          title="No hybrid timeline initialized"
          description={jobId ? 'Open this video in the AI Timeline Editor to trim clips, adjust captions, mix footage, and compare versions.' : 'Create or select a job to initialize a hybrid timeline.'}
          action={canProduce && jobId ? (
            <button type="button" className="button primary" disabled={initTimeline.isPending} onClick={() => initTimeline.mutate()}>
              <Wand2 size={16} aria-hidden />{initTimeline.isPending ? 'Initializing…' : 'Open in AI Timeline Editor'}
            </button>
          ) : undefined}
        />
      ) : <>
        <div className="editor-status">
          <div className="actions">
            <Status value={current.status} />
            <small>{current.width} × {current.height} at {current.timebase_fps} fps</small>
            {executeEdit.isPending && <span role="status">Rendering a new version. The current video remains available.</span>}
            {safeMedia(current.video_url ?? undefined) && <a className="button compact" href={`${safeMedia(current.video_url ?? undefined)}?download=true`} download>Download MP4</a>}
            {current.job_id && current.rendered_version_id && <Link className="button compact"
              to={`/jobs/${encodeURIComponent(current.job_id)}?version=${encodeURIComponent(current.rendered_version_id)}#version-review`}>Open version in review</Link>}
            {canProduce && !current.video_url && <button type="button" className="button primary compact"
              disabled={renderTimeline.isPending || executeEdit.isPending} onClick={() => renderTimeline.mutate(current.id)}>
              <Play size={15} aria-hidden />{renderTimeline.isPending ? 'Rendering…' : 'Render timeline MP4'}
            </button>}
            {canProduce && !isLatest && <button type="button" className="button compact"
              disabled={restoreTimeline.isPending || executeEdit.isPending} onClick={() => restoreTimeline.mutate(current.id)}>
              <RotateCcw size={14} aria-hidden />{restoreTimeline.isPending ? 'Restoring…' : 'Restore as new version'}
            </button>}
          </div>
          {current.edit_instruction && <p className="muted">{current.edit_instruction}</p>}
        </div>
        <TimelineWorkspace key={current.id} revision={current} selected={selectedClip} selectClip={setTargetClipId}
          references={mediaQuery.data?.assets ?? []} />
        {creativeQa && <details className="data-details">
          <summary>Creative QA &amp; repair suggestions ({creativeQa.measured_findings?.length ?? 0})</summary>
          <div className="stack">
            {creativeQa.measured_findings?.map((finding, index) => <p key={index}><strong>{words(finding.dimension)}</strong> {finding.detail}</p>)}
            {canProduce && isLatest && creativeQa.repair_suggestions?.map((suggestion, index) =>
              <button key={index} type="button" className="button compact" onClick={() => setInstruction(suggestion.instruction)}>
                Use suggestion: {suggestion.reason}
              </button>)}
          </div>
        </details>}
        {canProduce && !isLatest && <p className="muted">Switch to the latest revision to plan an edit, or restore this version into a new revision.</p>}

        {canProduce && isLatest && (
          <form className="stack editor-edit-form" onSubmit={e => {
            e.preventDefault()
            if (!instruction.trim()) return
            if (planEdit.isPending || executeEdit.isPending) return
            planEdit.mutate({ instruction: instruction.trim(), use_llm: useModel, ...(target ? { target_clip_id: target } : {}) })
          }}>
            <h3>Plan an edit</h3>
            <div className="form-grid">
              <Field label="Natural-language edit instruction" hint="Examples: Shorten the introduction to 2s, make captions larger, change transition to fade_black.">
                <input value={instruction} onChange={e => setInstruction(e.target.value)} maxLength={2000} placeholder="Shorten the introduction, make captions larger, and improve the transition." />
              </Field>
              <Field label="Target video clip (optional)">
                <select value={target} onChange={e => setTargetClipId(e.target.value)}>
                  <option value="">Auto-detect from instruction</option>
                  {videoClips.map(c => <option key={c.id} value={c.id}>{c.label || c.id} ({words(c.clip_type)})</option>)}
                </select>
              </Field>
            </div>
            <Field label="Planning mode" hint="Model planning uses a connected research provider and may incur up to USD 0.25 before execution.">
              <select value={useModel ? 'model' : 'basic'} onChange={event => { setUseModel(event.target.value === 'model'); planEdit.reset() }}>
                <option value="basic">Basic rules (local)</option><option value="model">Connected model (paid)</option>
              </select>
            </Field>
            <label className="check"><input type="checkbox" checked={useEditingGraph}
              onChange={event => { setUseEditingGraph(event.target.checked); planEdit.reset() }} />Use LangGraph revision planning</label>
            <ErrorNotice error={planEdit.error} />
            <div className="actions">
              <button className="button primary"
                disabled={planEdit.isPending || executeEdit.isPending || instruction.trim().length < 2}>
                <Sparkles size={15} aria-hidden />{planEdit.isPending ? 'Planning edit…' : useModel ? 'Plan with connected model' : 'Plan basic edit'}
              </button>
            </div>
          </form>
        )}

        {executingEdit && <p className="notice" role="status">
          The replacement clip is processing. The new version will appear here when it is ready.
        </p>}
        {executingEdit?.error && <ErrorNotice error={executingEdit.error} />}
        {finishedEdit?.status === 'failed' && <ErrorNotice error={finishedEdit.error} />}
        {finishedEdit?.status === 'completed' && finishedEdit.target_revision_id && current.id !== finishedEdit.target_revision_id && (
          <button className="button compact" type="button" onClick={() => setSelectedId(finishedEdit.target_revision_id!)}>
            Open rendered edit
          </button>
        )}

        {pendingEdit && (
          <article className="evidence stack">
            <div className="list-row">
              <strong>Proposed edit plan ({words(pendingEdit.strategy)} route)</strong>
              <span>Estimated execution cost: {pendingEdit.estimated_cost_usd == null ? 'Unavailable' : dollars.format(pendingEdit.estimated_cost_usd)}</span>
            </div>
            <p>{pendingEdit.planner_mode === 'model' ? `Connected model / ${pendingEdit.planner_model ?? 'model unavailable'}`
              : pendingEdit.planner_mode === 'basic' ? 'Basic rules' : 'Planning mode unavailable for this record'}</p>
            <p>{pendingEdit.edit_plan.summary}</p>
            {pendingEdit.edit_plan.affected_scene_ids.length > 0 && <small>Scenes: {pendingEdit.edit_plan.affected_scene_ids.join(', ')}</small>}
            <small>Tools: {pendingEdit.edit_plan.required_tools.join(', ')}</small>
            <ul>
              {pendingEdit.edit_plan.operations.map((op, idx) => (
                <li key={idx}><code>{op.op}</code> via <strong>{op.route}</strong>{op.target_clip_id ? ` on ${op.target_clip_id}` : ''}</li>
              ))}
            </ul>
            {canProduce && isLatest && <div className="actions">
              {paidEdit && <label className="check"><input type="checkbox" checked={confirmedPlanId === pendingEdit.id}
                onChange={e => setConfirmedPlanId(e.target.checked ? pendingEdit.id : '')} />Confirm estimated cost</label>}
              <button type="button" className="button primary compact"
                disabled={executeEdit.isPending || planEdit.isPending || (paidEdit && confirmedPlanId !== pendingEdit.id)}
                onClick={() => executeEdit.mutate(pendingEdit.id)}>
                {executeEdit.isPending ? 'Executing & rendering…' : 'Execute edit & render version'}
              </button>
            </div>}
          </article>
        )}

        {compareTarget && (
          <details className="data-details">
            <summary><History size={14} aria-hidden /> Compare v{current.version_number} against v{compareTarget.version_number}</summary>
            <div className="stack">
              <Field label="Compare with version">
                <select value={compareTarget.id} onChange={e => setCompareId(e.target.value)}>
                  {revisions.filter(r => r.id !== current.id).map(r => <option key={r.id} value={r.id}>Timeline v{r.version_number}</option>)}
                </select>
              </Field>
              <dl className="detail-grid">
                <div><dt>Previous duration</dt><dd>{(compareTarget.total_frames / compareTarget.timebase_fps).toFixed(2)}s</dd></div>
                <div><dt>Current duration</dt><dd>{(current.total_frames / current.timebase_fps).toFixed(2)}s</dd></div>
                <div><dt>Previous SHA-256</dt><dd><code>{compareTarget.sha256.slice(0, 12)}…</code></dd></div>
                <div><dt>Current SHA-256</dt><dd><code>{current.sha256.slice(0, 12)}…</code></dd></div>
              </dl>
              {compareTarget.video_url && (
                <video src={safeMedia(compareTarget.video_url)} poster={safeMedia(compareTarget.thumbnail_url ?? undefined)}
                  controls preload="metadata" playsInline aria-label={`Comparison version ${compareTarget.version_number}`} className="editor-comparison" />
              )}
            </div>
          </details>
        )}

        {(editsQuery.data?.length ?? 0) > 0 && (
          <details className="data-details">
            <summary>Edit history ({editsQuery.data!.length})</summary>
            <div className="stack">
              {editsQuery.data!.map(ed => (
                <div key={ed.id} className="evidence">
                  <div className="list-row"><strong>{ed.instruction}</strong><Status value={ed.status} /></div>
                  <small>{words(ed.strategy)} · {dateTime(ed.created_at)}{ed.actual_cost_usd != null ? ` · ${dollars.format(ed.actual_cost_usd)}` : ''}</small>
                  {ed.error?.message && <p>{ed.error.message}</p>}
                  {ed.execution_log.length > 0 && <DataDetails title="Execution log" value={ed.execution_log} />}
                </div>
              ))}
            </div>
          </details>
        )}
      </>}
    </div>
  </Panel>
}
