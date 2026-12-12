import { ArrowUpRight, Clapperboard, Clock3, Pause, Play, Plus } from 'lucide-react'
import { useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { request, safeExternal } from './api'
import type { Account, CreateVideo, Preset, ProductionPreset, Provider, Rule, Template } from './api'
import { dateTime, Empty, ErrorNotice, Field, fieldNumber, fieldText, Heading, Loading, Panel, Status, useAction, useIntentKey, useResource, words } from './ui'

const presets = {
  fast: { width: 720, height: 1280, fps: 24, crf: 25, concurrency: 2 },
  balanced: { width: 720, height: 1280, fps: 30, crf: 22, concurrency: 2 },
  studio: { width: 1080, height: 1920, fps: 30, crf: 19, concurrency: 4 },
}
const styleLabels = {
  motion_graphics: 'Motion graphics',
  mascot: '2D mascot',
  doodle: 'Doodle',
  comics: 'Motion comics',
  animated_documentary: 'Animated documentary',
  custom: 'Custom coded style',
}
const researchProviders = [['openai', 'OpenAI'], ['anthropic', 'Anthropic'], ['gemini', 'Gemini']]
const productionProviders = [['openai_agents', 'OpenAI Agents'], ['claude_managed', 'Claude Managed Agents']]

function ProviderFields({ stage, providers, initial }: {
  stage: 'stage1' | 'stage2'; providers: Provider[]; initial?: CreateVideo['stage1'] | CreateVideo['stage2']
}) {
  const [provider, setProvider] = useState(initial?.provider ?? 'auto')
  const [model, setModel] = useState(initial?.model ?? '')
  const choices = stage === 'stage1' ? researchProviders : productionProviders
  const match = providers.find(item => item.provider_id === provider)
  const models = (match?.models ?? []).map(model => typeof model === 'string' ? model : model.id ?? model.model_id).filter((item): item is string => Boolean(item))
  const knownEfforts = match?.limits?.model_reasoning_efforts ?? {}
  const efforts = knownEfforts[model] ?? []
  return <div className="stack provider-fields">
    <Field label={stage === 'stage1' ? 'Research and story provider' : 'Production provider'}>
      <select name={stage} value={provider} onChange={event => { setProvider(event.target.value); setModel('') }}>
        <option value="auto">Auto</option>
        {choices.map(([value, title]) => {
          const availability = providers.find(item => item.provider_id === value)?.status
          return <option key={value} value={value}>{title}{availability && availability.toUpperCase() !== 'READY' ? ` (${words(availability.toLowerCase())})` : ''}</option>
        })}
      </select>
    </Field>
    {match && <div className="within-field"><Status value={match.status} />{match.reason && <small>{match.reason}</small>}</div>}
    {provider !== 'auto' && <Field label="Model" hint={match?.limits?.default_model ? `Application default is ${match.limits.default_model} when no model is configured.` : 'Leave blank to use the configured provider model.'}>
      <input name={`${stage}_model`} list={`${stage}_models`} value={model} maxLength={128}
        onChange={event => setModel(event.target.value)} />
      <datalist id={`${stage}_models`}>
        {[...new Set([...Object.keys(knownEfforts), ...models])].map(id => <option key={id} value={id} />)}
      </datalist>
    </Field>}
    {efforts.length > 0 && <Field key={model} label={stage === 'stage2' ? 'Coding agent reasoning effort' : 'Research and story reasoning effort'}>
      <select name={`${stage}_reasoning_effort`} defaultValue={initial?.model === model ? initial.reasoning_effort ?? '' : ''}>
        <option value="">Provider default</option>
        {efforts.map(effort => <option key={effort} value={effort}>{words(effort)}</option>)}
      </select>
    </Field>}
  </div>
}

function ProductionFields({ initial, autonomous }: { initial?: Partial<CreateVideo>; autonomous?: boolean }) {
  const [preset, setPreset] = useState<Preset>(initial?.generation?.preset ?? 'balanced')
  const [useDefaults, setUseDefaults] = useState(true)
  const providers = useResource<Provider[]>('/providers')
  const accounts = useResource<Account[]>('/publish-accounts')
  const templates = useResource<Template[]>('/templates')
  const [style, setStyle] = useState(initial?.style_id ?? 'motion_graphics')
  const currentTemplate = templates.data?.find(template => template.id === style)
  const registeredStyles = templates.data ?? []
  const selectedRender = useDefaults && preset === initial?.generation?.preset ? initial.generation.render : presets[preset]
  return <>
    <Panel title={autonomous ? 'Production defaults' : 'Creative brief'}>
      <div className="panel-body form-grid">
        {!autonomous && <>
          <Field label="Topic"><input name="topic" maxLength={240} defaultValue={initial?.topic} placeholder="Why do fireflies glow? (or leave blank for genre)" /></Field>
          <Field label="Creative direction" hint="Include tone, character/scene behavior, audio cues, and visual references."><textarea name="brief" maxLength={5000} rows={3} defaultValue={initial?.brief} /></Field>
          <Field label="Research region"><input name="video_region" required pattern="[A-Z]{2}" defaultValue={initial?.region ?? 'IN'} /></Field>
        </>}
        <Field label="Audience"><input name="audience" maxLength={200} defaultValue={initial?.audience ?? ''} placeholder="Curious general audience" /></Field>
        <Field label="Genre"><input name="genre" maxLength={80} defaultValue={initial?.genre ?? 'educational'} /></Field>
        <Field label="Language"><input name="language" required maxLength={30} defaultValue={initial?.language ?? 'en'} /></Field>
        <Field label="Duration in seconds"><input name="duration" type="number" min={6} max={90} step={1} required defaultValue={initial?.target_duration_seconds ?? 45} /></Field>
        <Field label="Animation style" hint={currentTemplate?.license ?? currentTemplate?.reason}>
          <select name="style_id" value={style} onChange={event => setStyle(event.target.value)}>
            {Object.entries(styleLabels).map(([value, label]) => {
              const status = registeredStyles.find(template => template.id === value)?.status
              return <option value={value} key={value} disabled={templates.isSuccess && status?.toLowerCase() !== 'ready'}>
                {label}{templates.isSuccess && status?.toLowerCase() !== 'ready' ? ' (unavailable)' : ''}
              </option>
            })}
            {registeredStyles.filter(template => !(template.id in styleLabels)).map(template => <option value={template.id} disabled key={template.id}>{template.label} (unavailable)</option>)}
          </select>
        </Field>
        {currentTemplate?.voice_ids?.length ? <Field label="Narration voice"><select name="voice_id" defaultValue={initial?.voice_id ?? ''}>
          <option value="">Template default</option>{currentTemplate.voice_ids.map(voice => <option value={voice} key={voice}>{words(voice)}</option>)}
        </select></Field> : null}
      </div>
      <ErrorNotice error={templates.error} />
    </Panel>
    <Panel title="Providers and delivery">
      <div className="panel-body stack">
        <ErrorNotice error={providers.error} />
        <div className="form-grid">
          <ProviderFields stage="stage1" providers={providers.data ?? []} initial={initial?.stage1} />
          <ProviderFields stage="stage2" providers={providers.data ?? []} initial={initial?.stage2} />
        </div>
        <dl className="detail-grid"><div><dt>Stage 2 coding</dt><dd>Video Coding Agent</dd></div><div><dt>Renderer</dt><dd>Source-executing sandbox</dd></div><div><dt>Format</dt><dd>9:16 portrait MP4</dd></div><div><dt>Release</dt><dd>Human approval required</dd></div></dl>
        <ErrorNotice error={accounts.error} />
        {accounts.data?.length ? <fieldset className="field-box"><legend>Proposed publishing accounts</legend>
          {accounts.data.map(account => <label className="check" key={account.id}><input type="checkbox" name="destination" value={account.id}
            defaultChecked={initial?.stage3?.destination_account_ids.includes(account.id)} />{account.label ?? account.name ?? words(account.provider ?? account.platform ?? account.id)} <Status value={account.status} /></label>)}
        </fieldset> : !accounts.isPending && !accounts.error && <p className="muted">No publishing accounts connected.</p>}
      </div>
    </Panel>
    <Panel title="Production settings">
      <div className="panel-body stack">
        <fieldset className="field-box"><legend>Speed and quality preset</legend>
          <div className="preset-options">{(Object.keys(presets) as Preset[]).map(value => <label key={value} className={`preset ${preset === value ? 'selected' : ''}`}>
            <input name="preset" type="radio" value={value} checked={preset === value} onChange={() => { setPreset(value); setUseDefaults(false) }} />
            <strong>{words(value)}</strong><small>{presets[value].width} × {presets[value].height} at {presets[value].fps} fps</small>
          </label>)}</div>
        </fieldset>
        <Field label="Maximum job spend (USD)" hint="This cap applies to the new job. Provider time and usage vary.">
          <input name="max_cost" type="number" min={0.01} max={100} step="0.01" required defaultValue={initial?.generation?.max_cost ?? 5} />
        </Field>
        <details className="data-details"><summary>Advanced settings</summary>
          <div className="form-grid" key={preset}>
            <Field label="Portrait size"><select name="width" defaultValue={selectedRender.width}><option value={720}>720 × 1280</option><option value={1080}>1080 × 1920</option></select></Field>
            <Field label="Frames per second"><select name="fps" defaultValue={selectedRender.fps}><option value={24}>24 fps</option><option value={30}>30 fps</option></select></Field>
            <Field label="Encoder CRF"><input name="crf" type="number" min={18} max={30} defaultValue={selectedRender.crf ?? 22} required /></Field>
            <Field label="Render concurrency"><input name="concurrency" type="number" min={1} max={4} defaultValue={selectedRender.concurrency ?? 2} required /></Field>
            <Field label="Queue priority"><input name="priority" type="number" min={0} max={10} defaultValue={initial?.generation?.priority ?? 0} required /></Field>
            <Field label="Time limit in seconds"><input name="timeout_seconds" type="number" min={60} max={3600} defaultValue={initial?.generation?.timeout_seconds ?? 900} required /></Field>
            <Field label="Maximum attempts"><input name="max_iterations" type="number" min={1} max={3} defaultValue={initial?.generation?.max_iterations ?? 2} required /></Field>
            <Field label="Stage 1 source budget"><input name="source_budget" type="number" min={2} max={12} placeholder="Preset default" defaultValue={initial?.stage1?.source_budget ?? ''} /></Field>
            <Field label="Stage 2 execution mode"><select name="execution_mode" defaultValue={initial?.stage2?.execution_mode ?? 'hybrid'}>
              <option value="hybrid">Hybrid (agent codes, worker renders)</option><option value="cloud">Cloud render (fallback to hybrid)</option><option value="auto">Auto</option>
            </select></Field>
            <Field label="Music & soundscape"><select name="music" defaultValue={initial?.generation?.render.music ?? 'auto'}>
              <option value="auto">Director brief / scene score</option><option value="original">Always synthesize score</option><option value="off">Off</option>
            </select></Field>
          </div>
          <label className="check"><input name="narration" type="checkbox" defaultChecked={initial?.generation?.render.narration ?? true} />Include narration</label>
          <label className="check"><input name="captions" type="checkbox" defaultChecked={initial?.generation?.render.caption ?? true} />Include captions</label>
        </details>
      </div>
    </Panel>
  </>
}

function videoFromForm(form: FormData, autonomous = false): CreateVideo {
  const width = fieldNumber(form, 'width')
  const sourceBudgetRaw = fieldText(form, 'source_budget')
  const reasoning = fieldText(form, 'stage1_reasoning_effort')
  return {
    schema_version: '1.0.0',
    entry_mode: autonomous ? 'autonomous' : 'manual',
    topic: autonomous ? undefined : (fieldText(form, 'topic') || undefined),
    brief: fieldText(form, 'brief') || undefined,
    genre: fieldText(form, 'genre') || undefined, audience: fieldText(form, 'audience') || undefined,
    style_id: fieldText(form, 'style_id'), language: fieldText(form, 'language'), region: fieldText(form, autonomous ? 'region' : 'video_region'),
    voice_id: fieldText(form, 'voice_id') || undefined,
    target_duration_seconds: fieldNumber(form, 'duration'), aspect_ratio: '9:16',
    stage1: {
      provider: fieldText(form, 'stage1'),
      model: fieldText(form, 'stage1_model') || undefined,
      reasoning_effort: (reasoning || undefined) as CreateVideo['stage1']['reasoning_effort'],
      source_budget: sourceBudgetRaw ? Number(sourceBudgetRaw) : undefined,
    },
    stage2: {
      provider: fieldText(form, 'stage2'),
      model: fieldText(form, 'stage2_model') || undefined,
      reasoning_effort: (fieldText(form, 'stage2_reasoning_effort') || undefined) as CreateVideo['stage2']['reasoning_effort'],
      execution_mode: (fieldText(form, 'execution_mode') || 'hybrid') as CreateVideo['stage2']['execution_mode'],
    },
    stage3: { approval_required: true, destination_account_ids: form.getAll('destination').map(String) },
    generation: {
      preset: fieldText(form, 'preset') as Preset, priority: fieldNumber(form, 'priority'),
      timeout_seconds: fieldNumber(form, 'timeout_seconds'), max_iterations: fieldNumber(form, 'max_iterations'), max_cost: fieldNumber(form, 'max_cost'),
      render: {
        width, height: width === 1080 ? 1920 : 1280, fps: fieldNumber(form, 'fps'), codec: 'h264',
        concurrency: fieldNumber(form, 'concurrency'), crf: fieldNumber(form, 'crf'),
        narration: form.has('narration'), caption: form.has('captions'),
        music: (fieldText(form, 'music') || 'auto') as 'auto' | 'original' | 'off',
      },
    },
  }
}

function PresetControls({ onLoad, autonomous = false }: { onLoad: (preset: ProductionPreset) => void; autonomous?: boolean }) {
  const presets = useResource<ProductionPreset[]>('/production-presets')
  const [name, setName] = useState('')
  const [selected, setSelected] = useState('')
  const save = useAction((video: CreateVideo) => request<ProductionPreset>('/production-presets', {
    method: 'POST', body: { name: name.trim(), video },
  }), () => setName(''))
  return <Panel title="Saved production presets">
    <div className="panel-body stack">
      <div className="form-grid">
        <Field label="Saved preset">
          <select value={selected} onChange={event => setSelected(event.target.value)}>
            <option value="">Select a preset</option>
            {presets.data?.map(preset => <option value={preset.id} key={preset.id}>{preset.name}</option>)}
          </select>
        </Field>
        <Field label="New preset name"><input value={name} maxLength={80} onChange={event => setName(event.target.value)} /></Field>
      </div>
      <div className="actions">
        <button className="button compact" type="button" disabled={!selected} onClick={() => {
          const preset = presets.data?.find(item => item.id === selected)
          if (preset) onLoad(preset)
        }}>Apply preset</button>
        <button className="button compact" type="button" disabled={!name.trim() || save.isPending} onClick={event => {
          const form = event.currentTarget.form
          if (form) save.mutate(videoFromForm(new FormData(form), autonomous))
        }}>Save current settings as preset</button>
      </div>
      <ErrorNotice error={save.error || presets.error} />
      {save.isSuccess && <p role="status">Preset saved.</p>}
    </div>
  </Panel>
}

export function CreatePage() {
  const [autonomous, setAutonomous] = useState(false)
  const navigate = useNavigate()
  const reused = useLocation().state as { config?: CreateVideo } | null
  const [loaded, setLoaded] = useState<{ key: number; video: CreateVideo }>()
  const form = useRef<HTMLFormElement>(null)
  const preflight = useAction((body: CreateVideo) => request<{
    stage1: { provider: string; model: string }; stage2: { provider: string; model: string }; job_budget_usd: number
    research_standard_rates_usd_per_million?: { input: number; output: number } | null
  }>('/videos/preflight', { method: 'POST', body }))
  const keyFor = useIntentKey()
  const action = useAction((body: CreateVideo) => request<{ job_id: string }>('/videos', {
    method: 'POST', body, idempotencyKey: keyFor(body),
  }), result => navigate(`/jobs/${encodeURIComponent(result.job_id)}`))
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    action.mutate(videoFromForm(new FormData(event.currentTarget)))
  }
  return <>
    <Heading title="Create video" description="Set the creative direction and queue a new production." />
    <div className="segmented" aria-label="Creation mode"><button className="button" type="button" aria-pressed={!autonomous} onClick={() => setAutonomous(false)}>Manual brief</button>
      <button className="button" type="button" aria-pressed={autonomous} onClick={() => setAutonomous(true)}>Autopilot</button></div>
    {autonomous ? <Panel title="Discover a topic"><Empty title="Start from a scheduled or one-time rule"
      description="Set the audience and source requirements. Autopilot will propose a topic and use the same review workflow."
      action={<Link className="button primary" to="/autopilot">Configure Autopilot <ArrowUpRight size={15} aria-hidden /></Link>} /></Panel>
      : <form className="stack form-page" ref={form} onSubmit={submit}>
        <PresetControls onLoad={preset => {
          const fields = form.current && new FormData(form.current)
          const topic = fields ? fieldText(fields, 'topic') : ''
          const brief = fields ? fieldText(fields, 'brief') : ''
          setLoaded(previous => ({ key: (previous?.key ?? 0) + 1, video: { ...preset.video, topic, brief } }))
          preflight.reset()
        }} />
        <ProductionFields key={loaded?.key ?? 0} initial={loaded?.video ?? reused?.config} />
        <ErrorNotice error={action.error || preflight.error} />
        {preflight.data && <div className="notice good" role="status">
          The last setup check confirmed access to {preflight.data.stage1.model} and {preflight.data.stage2.model}.
          The requested job budget is USD {preflight.data.job_budget_usd.toFixed(2)}. Managed write access is verified during production.
          {preflight.data.research_standard_rates_usd_per_million && <div>Standard research rate per million tokens:
            USD {preflight.data.research_standard_rates_usd_per_million.input.toFixed(2)} input and
            USD {preflight.data.research_standard_rates_usd_per_million.output.toFixed(2)} output.</div>}
        </div>}
        <div className="form-actions">
          <button className="button" type="button" disabled={preflight.isPending || action.isPending}
            onClick={() => { if (form.current?.reportValidity()) preflight.mutate(videoFromForm(new FormData(form.current))) }}>
            {preflight.isPending ? 'Checking…' : 'Check setup'}
          </button>
          <button className="button primary" disabled={action.isPending}><Clapperboard size={17} aria-hidden />{action.isPending ? 'Queuing…' : 'Queue video'}</button>
        </div>
      </form>}
  </>
}

type Candidate = {
  topic?: string; title?: string; selection_reason?: string; score?: number; url?: string; region?: string
  sources?: { url?: string; title?: string; publisher?: string; published_at?: string }[]
  score_components?: Record<string, number>; published_at?: string; observed_at?: string
}
const commaList = (field: string) => field.split(',').map(item => item.trim()).filter(Boolean)
function ruleInput(rule: Rule): Omit<Rule, 'id' | 'next_run_at'> {
  return {
    name: rule.name, enabled: rule.enabled, timezone: rule.timezone, local_time: rule.local_time,
    region: rule.region, audience: rule.audience, language: rule.language, categories: rule.categories, exclusions: rule.exclusions,
    max_daily_jobs: rule.max_daily_jobs, max_daily_spend: rule.max_daily_spend, max_age_hours: rule.max_age_hours,
    min_sources: rule.min_sources, video: rule.video,
  }
}

function RuleForm({ rule, onDone }: { rule?: Rule; onDone: () => void }) {
  const [loaded, setLoaded] = useState<{ key: number; video: CreateVideo }>()
  const keyFor = useIntentKey()
  const action = useAction((body: Omit<Rule, 'id'>) => request(rule ? `/autopilot/rules/${encodeURIComponent(rule.id)}` : '/autopilot/rules', {
    method: rule ? 'PATCH' : 'POST', body, idempotencyKey: keyFor(body),
  }), onDone)
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    action.mutate({
      name: fieldText(form, 'name'), enabled: form.has('enabled'), timezone: fieldText(form, 'timezone'), local_time: fieldText(form, 'local_time'),
      region: fieldText(form, 'region'), audience: fieldText(form, 'audience') || 'General audience', language: fieldText(form, 'language'),
      categories: commaList(fieldText(form, 'categories')), exclusions: commaList(fieldText(form, 'exclusions')),
      max_daily_jobs: fieldNumber(form, 'max_daily_jobs'), max_daily_spend: fieldNumber(form, 'max_daily_spend'),
      max_age_hours: fieldNumber(form, 'max_age_hours'), min_sources: fieldNumber(form, 'min_sources'), video: videoFromForm(form, true),
    })
  }
  return <form onSubmit={submit} className="stack">
    <Panel title={rule ? 'Edit discovery rule' : 'New discovery rule'}>
      <div className="panel-body form-grid">
        <Field label="Rule name"><input name="name" required maxLength={100} defaultValue={rule?.name} /></Field>
        <Field label="Time zone" hint="IANA name, such as Asia/Kolkata."><input name="timezone" required defaultValue={rule?.timezone ?? 'Asia/Kolkata'} /></Field>
        <Field label="Daily start time"><input type="time" name="local_time" required defaultValue={rule?.local_time ?? '09:00'} /></Field>
        <Field label="Trend region"><input name="region" required pattern="[A-Z]{2}" defaultValue={rule?.region ?? 'IN'} /></Field>
        <Field label="Categories" hint="Separate categories with commas."><input name="categories" defaultValue={rule?.categories.join(', ')} /></Field>
        <Field label="Excluded topics" hint="Separate topics with commas."><input name="exclusions" defaultValue={rule?.exclusions.join(', ')} /></Field>
        <Field label="Maximum videos per day"><input name="max_daily_jobs" type="number" min={1} max={10} required defaultValue={rule?.max_daily_jobs ?? 1} /></Field>
        <Field label="Daily spend cap (USD)"><input name="max_daily_spend" type="number" min={0.01} max={1000} step="0.01" required defaultValue={rule?.max_daily_spend ?? 5} /></Field>
        <Field label="Maximum topic age (hours)"><input name="max_age_hours" type="number" min={12} max={720} required defaultValue={rule?.max_age_hours ?? 72} /></Field>
        <Field label="Minimum sources"><input name="min_sources" type="number" min={2} max={4} required defaultValue={rule?.min_sources ?? 2} /></Field>
        <label className="check"><input type="checkbox" name="enabled" defaultChecked={rule?.enabled ?? false} />Enable daily scheduling</label>
      </div>
    </Panel>
    <PresetControls autonomous onLoad={preset =>
      setLoaded(previous => ({ key: (previous?.key ?? 0) + 1, video: preset.video }))} />
    <ProductionFields autonomous key={loaded?.key ?? 0} initial={loaded?.video ?? rule?.video} />
    <ErrorNotice error={action.error} />
    <div className="actions"><button className="button primary" disabled={action.isPending}>{action.isPending ? 'Saving…' : 'Save rule'}</button><button type="button" className="button" onClick={onDone}>Close editor</button></div>
  </form>
}

export function AutopilotPage() {
  const rules = useResource<Rule[]>('/autopilot/rules', { poll: 15000 })
  const [editor, setEditor] = useState<Rule | 'new' | null>(null)
  const [results, setResults] = useState<{ name: string; candidates: Candidate[] }>()
  const navigate = useNavigate()
  const keyFor = useIntentKey()
  const action = useAction(async ({ rule, operation }: { rule: Rule; operation: 'trigger' | 'pause' | 'dry-run' | 'resume' }) => {
    const path = `/autopilot/rules/${encodeURIComponent(rule.id)}`
    if (operation === 'trigger') {
      const result = await request<{ job_id: string }>(`${path}/trigger`, { method: 'POST', idempotencyKey: keyFor({ rule: rule.id, operation }) })
      navigate(`/jobs/${encodeURIComponent(result.job_id)}`)
    } else if (operation === 'resume') {
      await request(path, { method: 'PATCH', body: { ...ruleInput(rule), enabled: true } })
    } else if (operation === 'dry-run') {
      const candidates = await request<Candidate[]>(`${path}/dry-run`, { method: 'POST' })
      setResults({ name: rule.name, candidates })
    } else {
      await request(`${path}/pause`, { method: 'POST' })
    }
  })
  return <>
    <Heading title="Autopilot" description="Schedule evidence-backed discovery and route finished videos to human review."
      actions={!editor && <button type="button" className="button primary" onClick={() => setEditor('new')}><Plus size={17} aria-hidden />New rule</button>} />
    <div className="stack">
      {editor && <RuleForm key={editor === 'new' ? 'new' : editor.id} rule={editor === 'new' ? undefined : editor} onDone={() => setEditor(null)} />}
      <Panel title="Discovery rules">
        {rules.isPending && <Loading />}
        <ErrorNotice error={rules.error || action.error} />
        {rules.data?.length === 0 && <Empty title="No discovery rules" description="Add a rule for scheduled or on-demand topic discovery." />}
        {rules.data?.map(rule => <div className="rule-row" key={rule.id}><Clock3 size={21} aria-hidden />
          <div><strong>{rule.name}</strong><p>{rule.local_time} {rule.timezone}, {rule.region}</p>{rule.next_run_at && <small>Next run {dateTime(rule.next_run_at)}</small>}
            {rule.last_run_at && <small>Last run {dateTime(rule.last_run_at)} {rule.last_result?.job_id && <Link to={`/jobs/${rule.last_result.job_id}`}>Open job</Link>}</small>}
            {rule.last_result?.reason && <small>{rule.last_result.reason}</small>}
          </div>
          <Status value={rule.enabled ? 'enabled' : 'paused'} />
          <div className="actions">
            <button type="button" className="button compact" onClick={() => setEditor(rule)}>Edit</button>
            <button type="button" className="button compact" disabled={action.isPending} onClick={() => action.mutate({ rule, operation: 'dry-run' })}>Dry run</button>
            <button type="button" className="button compact" disabled={action.isPending} onClick={() => action.mutate({ rule, operation: 'trigger' })}><Play size={15} aria-hidden />Run now</button>
            <button type="button" className="button compact" disabled={action.isPending} onClick={() => action.mutate({ rule, operation: rule.enabled ? 'pause' : 'resume' })}><Pause size={15} aria-hidden />{rule.enabled ? 'Pause' : 'Resume'}</button>
          </div>
        </div>)}
      </Panel>
      {results && <Panel title={`Discovery results for ${results.name}`}>
        {results.candidates.length === 0 ? <Empty title="No topics met the rule’s criteria" /> : <div className="panel-body stack">{results.candidates.map((candidate, index) => {
          const link = safeExternal(candidate.url)
          return <article className="evidence" key={`${candidate.topic ?? candidate.title}-${index}`}><strong>{candidate.topic ?? candidate.title ?? 'Discovered topic'}</strong>
            {candidate.score !== undefined && <small>Score {candidate.score}</small>}<p>{candidate.selection_reason}</p>
            {candidate.observed_at && <small>Observed {dateTime(candidate.observed_at)}</small>}
            {candidate.score_components && <dl className="detail-grid">{Object.entries(candidate.score_components).map(([key, score]) =>
              <div key={key}><dt>{words(key)}</dt><dd>{score}</dd></div>)}</dl>}
            {link && <a href={link} target="_blank" rel="noreferrer">Open source</a>}
            {candidate.sources?.map(source => {
              const url = safeExternal(source.url)
              return url && <div key={url}><a href={url} target="_blank" rel="noreferrer">{source.title || url}</a>
                {source.publisher && <small> {source.publisher}</small>}{source.published_at && <small> · {dateTime(source.published_at)}</small>}
              </div>
            })}
          </article>
        })}</div>}
      </Panel>}
    </div>
  </>
}
