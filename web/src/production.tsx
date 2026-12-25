import { ArrowUpRight, Clapperboard, Clock3, Pause, Play, Plus } from 'lucide-react'
import { useLayoutEffect, useRef, useState } from 'react'
import type { FormEvent, ReactNode } from 'react'
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom'
import { ApiError, createIdempotencyKey, request, safeExternal } from './api'
import type { Account, AgentModelOverride, CreateVideo, CreativeProject, Identity, PlatformProfile, Preset, ProductionPreset, ProductionQuote, ProductionTargetInput, Provider, Rule, SpeakerCastEntry, Template, VoiceConfiguration } from './api'
import { ReferencePicker } from './references'
import { SkillChoices } from './skills'
import { StylePreviews, styleLabels } from './style-previews'
import { dateTime, Empty, ErrorNotice, Field, fieldNumber, fieldText, Heading, Loading, Panel, Status, useAction, useIntentKey, useResource, words } from './ui'
import { VoiceBrowserPanel } from './voice-browser'

const presets = {
  fast: { width: 720, height: 1280, fps: 24, crf: 25, concurrency: 2 },
  balanced: { width: 720, height: 1280, fps: 30, crf: 22, concurrency: 2 },
  studio: { width: 1080, height: 1920, fps: 30, crf: 19, concurrency: 4 },
}
const researchProviders = [['openai', 'OpenAI'], ['anthropic', 'Anthropic'], ['gemini', 'Gemini']]
const productionProviders = [
  ['openai_agents', 'OpenAI Agents'],
  ['claude_managed', 'Claude Managed Agents'],
  ['self_managed_openai', 'Self-Managed OpenAI'],
]
const modelSpecialists = [
  ['director', 'Creative director'], ['researcher', 'Researcher'], ['fact_checker', 'Fact checker'], ['reference_continuity', 'Continuity specialist'],
  ['screenwriter', 'Screenwriter'], ['storyboard', 'Storyboard artist'], ['critic', 'Film critic'], ['video_coder', 'Video coding specialist'],
] as const

function SpecialistModelFields({ role, label, providers, initial }: {
  role: string; label: string; providers: Provider[]; initial?: AgentModelOverride
}) {
  const [provider, setProvider] = useState(initial?.provider ?? 'auto')
  const [model, setModel] = useState(initial?.model ?? '')
  const choices = role === 'video_coder' ? productionProviders : researchProviders
  const match = providers.find(item => item.provider_id === provider)
  const knownEfforts = match?.limits?.model_reasoning_efforts ?? {}
  const efforts = knownEfforts[model] ?? []
  return <details className="data-details">
    <summary>{label}{initial ? ' (override)' : ''}</summary>
    <div className="form-grid">
      <Field label={`${label} provider`}><select name={`${role}_provider_override`} value={provider}
        onChange={event => { setProvider(event.target.value); setModel('') }}>
        <option value="auto">Inherit stage provider</option>
        {choices.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
      </select></Field>
      <Field label={`${label} model override (optional)`}>
        <input name={`${role}_model_override`} maxLength={128} value={model} onChange={event => setModel(event.target.value)} />
      </Field>
      {efforts.length > 0 && <Field key={`${provider}-${model}`} label={`${label} reasoning effort`}>
        <select name={`${role}_effort_override`} defaultValue={initial?.provider === provider && initial.model === model ? initial.reasoning_effort ?? '' : ''}>
          <option value="">Use configured effort</option>
          {efforts.map(effort => <option value={effort} key={effort}>{words(effort)}</option>)}
        </select>
      </Field>}
      <Field label={`${label} maximum cost per operation (USD)`}>
        <input name={`${role}_max_cost_override`} type="number" min={0.01} max={100} step={0.01} defaultValue={initial?.max_cost_usd} />
      </Field>
    </div>
  </details>
}

function ProviderFields({ stage, providers, initial, skills }: {
  stage: 'stage1' | 'stage2'; providers: Provider[]; initial?: CreateVideo['stage1'] | CreateVideo['stage2']
  skills?: string[]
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
    {skills && <SkillChoices provider={provider} selected={skills} />}
  </div>
}

function DestinationSelector({
  profiles,
  accounts,
  initialTargets,
  initialAccountIds,
}: {
  profiles: PlatformProfile[]
  accounts: Account[]
  initialTargets?: ProductionTargetInput[]
  initialAccountIds?: string[]
}) {
  const defaultCatalog: { platform: ProductionTargetInput['platform']; surface: string; title: string; formatLabel: string; adapterReady: boolean; note: string }[] = profiles.length > 0
    ? profiles.map(p => ({
        platform: p.platform as ProductionTargetInput['platform'],
        surface: p.surface,
        title: `${words(p.platform)} ${words(p.surface)}`,
        formatLabel: p.recommended_output?.label ?? `${p.recommended_output?.width ?? 1080}×${p.recommended_output?.height ?? 1920}`,
        adapterReady: Boolean(p.account_requirements?.publish_adapter_available),
        note: p.account_requirements?.notes ?? '',
      }))
    : [
        { platform: 'instagram', surface: 'reels', title: 'Instagram Reels', formatLabel: '1080×1920 (9:16 vertical)', adapterReady: true, note: 'Direct Reels Graph API publishing when connected.' },
        { platform: 'youtube', surface: 'shorts', title: 'YouTube Shorts', formatLabel: '1080×1920 (9:16 vertical, up to 3 min)', adapterReady: true, note: 'YouTube Shorts eligibility verified.' },
        { platform: 'youtube', surface: 'standard', title: 'YouTube Standard', formatLabel: '1920×1080 (16:9 widescreen)', adapterReady: true, note: 'Landscape aspect reflow from shared creative source.' },
        { platform: 'tiktok', surface: 'video', title: 'TikTok Video', formatLabel: '1080×1920 (9:16 export-only)', adapterReady: false, note: 'Export-only MP4 ready for upload.' },
        { platform: 'linkedin', surface: 'video', title: 'LinkedIn Video', formatLabel: '1920×1080 (16:9 export-only)', adapterReady: false, note: 'Export-only widescreen MP4.' },
      ]

  const keyFor = (p: string, s: string) => `${p}:${s}`
  const [selectedMap, setSelectedMap] = useState<Record<string, { checked: boolean; exportOnly: boolean; accountId: string }>>(() => {
    const init: Record<string, { checked: boolean; exportOnly: boolean; accountId: string }> = {}
    for (const t of initialTargets ?? []) {
      init[keyFor(t.platform, t.surface)] = {
        checked: true,
        exportOnly: Boolean(t.export_only),
        accountId: t.account_id ?? '',
      }
    }
    return init
  })

  const serializedTargets: ProductionTargetInput[] = defaultCatalog.flatMap(item => {
    const entry = selectedMap[keyFor(item.platform, item.surface)]
    if (!entry?.checked) return []
    const readyAccounts = accounts.filter(a => (a.platform ?? a.provider) === item.platform && a.status === 'ready')
    const chosenAccount = entry.accountId || readyAccounts[0]?.id || ''
    const exportOnly = !item.adapterReady || entry.exportOnly || !chosenAccount
    return [{
      platform: item.platform,
      surface: item.surface,
      account_id: exportOnly ? null : chosenAccount,
      export_only: exportOnly,
    }]
  })

  return <div className="stack">
    <input type="hidden" name="targets_json" value={serializedTargets.length > 0 ? JSON.stringify(serializedTargets) : ''} />
    <div className="field-box">
      <div className="list-row">
        <strong>Where would you like to publish this video?</strong>
        <small>{serializedTargets.length > 0 ? `${serializedTargets.length} destination${serializedTargets.length === 1 ? '' : 's'} selected` : 'Pick one or more platforms — dimensions adapt automatically'}</small>
      </div>
      <div className="platform-grid" style={{ marginTop: 10 }}>
        {defaultCatalog.map(item => {
          const k = keyFor(item.platform, item.surface)
          const cur = selectedMap[k] ?? { checked: false, exportOnly: !item.adapterReady, accountId: '' }
          const matchingAccounts = accounts.filter(a => (a.platform ?? a.provider) === item.platform)
          const readyAccounts = matchingAccounts.filter(a => a.status === 'ready')
          return <div key={k} className={`platform-card ${cur.checked ? 'selected' : ''}`}>
            <label className="check">
              <input
                type="checkbox"
                checked={cur.checked}
                onChange={e => setSelectedMap(prev => ({
                  ...prev,
                  [k]: {
                    checked: e.target.checked,
                    exportOnly: !item.adapterReady || !readyAccounts.length,
                    accountId: readyAccounts[0]?.id ?? '',
                  },
                }))}
              />
              <strong>{item.title}</strong>
            </label>
            <small>{item.formatLabel}</small>
            {!item.adapterReady ? <Status value="export_only" /> : readyAccounts.length > 0
              ? <Status value="ready" /> : <small className="muted">No connected {words(item.platform)} account. Export MP4 available.</small>}
            {cur.checked && item.adapterReady && matchingAccounts.length > 0 && (
              <Field label="Account">
                <select value={cur.exportOnly ? '__export__' : (cur.accountId || readyAccounts[0]?.id || '')} onChange={e => {
                  const val = e.target.value
                  setSelectedMap(prev => ({
                    ...prev,
                    [k]: { ...cur, checked: true, exportOnly: val === '__export__', accountId: val === '__export__' ? '' : val },
                  }))
                }}>
                  {matchingAccounts.map(acc => <option key={acc.id} value={acc.id}>{acc.label ?? acc.name ?? acc.id} ({words(acc.status)})</option>)}
                  <option value="__export__">Export MP4 only (manual upload)</option>
                </select>
              </Field>
            )}
          </div>
        })}
      </div>
    </div>
    {accounts.length > 0 && <fieldset className="field-box"><legend>Proposed publishing accounts</legend>
      {accounts.map(account => <label className="check" key={account.id}><input type="checkbox" name="destination" value={account.id}
        defaultChecked={initialAccountIds?.includes(account.id)} />{account.label ?? account.name ?? words(account.provider ?? account.platform ?? account.id)} <Status value={account.status} /></label>)}
    </fieldset>}
  </div>
}

function ProductionFields({
  initial,
  autonomous,
  referenceStep,
  voiceConfig,
  speakerCast,
  onVoiceConfigChange,
  onSpeakerCastChange,
}: {
  initial?: Partial<CreateVideo>
  autonomous?: boolean
  referenceStep?: ReactNode
  voiceConfig: VoiceConfiguration | null
  speakerCast: Record<string, SpeakerCastEntry>
  onVoiceConfigChange: (next: VoiceConfiguration | null) => void
  onSpeakerCastChange: (next: Record<string, SpeakerCastEntry>) => void
}) {
  const [preset, setPreset] = useState<Preset>(initial?.generation?.preset ?? 'balanced')
  const [useDefaults, setUseDefaults] = useState(true)
  const me = useResource<Identity>('/me')
  const providers = useResource<Provider[]>('/providers')
  const accounts = useResource<Account[]>('/publish-accounts')
  const profiles = useResource<PlatformProfile[]>('/platform-profiles')
  const templates = useResource<Template[]>('/templates')
  const [style, setStyle] = useState(initial?.style_id ?? 'motion_graphics')
  const [useLangGraph, setUseLangGraph] = useState(initial?.execution?.workflow_engine !== 'legacy')
  const [voice, setVoice] = useState(initial?.voice_id ?? '')
  const [language, setLanguage] = useState(initial?.language ?? 'en')
  const [durationSeconds, setDurationSeconds] = useState(initial?.target_duration_seconds ?? 45)
  const [audition, setAudition] = useState(false)
  const [auditionFailed, setAuditionFailed] = useState(false)
  const currentTemplate = templates.data?.find(template => template.id === style)
  const auditionAvailable = currentTemplate?.voice_previews?.includes(voice)
    && ['en', 'english'].includes(language.trim().toLowerCase())
  const registeredStyles = templates.data ?? []
  const selectedRender = useDefaults && preset === initial?.generation?.preset ? initial.generation.render : presets[preset]
  const isAdmin = Boolean(me.data?.roles?.includes('admin'))
  return <>
    <div id={autonomous ? undefined : 'creation-brief'}><Panel title={autonomous ? 'Production defaults' : 'Creative brief'}>
      <div className="panel-body form-grid">
        {!autonomous && <>
          <Field label="Topic"><input name="topic" maxLength={240} defaultValue={initial?.topic} placeholder="Why do fireflies glow? (or leave blank for genre)" /></Field>
          <Field label="Creative direction" hint="Include tone, character/scene behavior, audio cues, and visual references."><textarea name="brief" maxLength={5000} rows={3} defaultValue={initial?.brief} /></Field>
          <Field label="Research region"><input name="video_region" required pattern="[A-Z]{2}" defaultValue={initial?.region ?? 'IN'} /></Field>
        </>}
        <Field label="Audience"><input name="audience" maxLength={200} defaultValue={initial?.audience ?? ''} placeholder="Curious general audience" /></Field>
        <Field label="Genre"><input name="genre" maxLength={80} defaultValue={initial?.genre ?? 'educational'} /></Field>
        <Field label="Language"><input name="language" required maxLength={30} value={language}
          onChange={event => { setLanguage(event.target.value); setAudition(false) }} /></Field>
        <Field label="Duration in seconds" hint="General studio jobs support 3–180s. Campaign profiles enforce their server-returned window (30–60s short/cut, 300–420s long); Instagram Reels platform limits come from the server profile."><input name="duration" type="number" min={3} max={420} step={1} required value={durationSeconds}
          onChange={event => setDurationSeconds(Number(event.target.value) || 0)} /></Field>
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
        {currentTemplate?.voice_ids?.length ? <div className="stack">
          <Field label="Narration voice"><select name="voice_id" value={voice}
            onChange={event => { setVoice(event.target.value); setAudition(false) }}>
            <option value="">Template default</option>
            {voice && !currentTemplate.voice_ids.includes(voice) && <option value={voice}>{words(voice)} (saved)</option>}
            {currentTemplate.voice_ids.map(id => <option value={id} key={id}>{words(id)}</option>)}
          </select></Field>
          {auditionAvailable && <div className="stack">
            <div><button type="button" className="button compact" onClick={() => {
              setAuditionFailed(false); setAudition(!audition)
            }}>{audition ? 'Close voice audition' : 'Audition voice'}</button></div>
            {audition && !auditionFailed && <audio
              src={`/api/v1/voices/${encodeURIComponent(voice)}/preview?language=${encodeURIComponent(language.trim())}`}
              controls autoPlay preload="none" aria-label="English system voice sample"
              onError={() => setAuditionFailed(true)} />}
            {audition && auditionFailed && <p role="status">The local voice sample could not be played.</p>}
          </div>}
        </div> : null}
      </div>
      <div className="panel-body">
        <VoiceBrowserPanel
          value={voiceConfig}
          speakerCast={speakerCast}
          language={language}
          durationSeconds={durationSeconds}
          onChange={onVoiceConfigChange}
          onSpeakerCastChange={onSpeakerCastChange}
          isAdmin={isAdmin}
        />
      </div>
      <div className="panel-body"><StylePreviews /></div>
      <ErrorNotice error={templates.error} />
    </Panel></div>
    {referenceStep}
    <div id={autonomous ? undefined : 'creation-production'} className="stack">
    <Panel title="Providers and delivery">
      <div className="panel-body stack">
        <ErrorNotice error={providers.error} />
        <div className="form-grid">
          <ProviderFields stage="stage1" providers={providers.data ?? []} initial={initial?.stage1} />
          <ProviderFields stage="stage2" providers={providers.data ?? []} initial={initial?.stage2}
            skills={autonomous ? undefined : initial?.skill_ids ?? []} />
        </div>
        <dl className="detail-grid"><div><dt>Stage 2 coding</dt><dd>Video Coding Agent</dd></div><div><dt>Renderer</dt><dd>Source-executing sandbox</dd></div><div><dt>Adaptation</dt><dd>Shared creative source + per-platform outputs</dd></div><div><dt>Release</dt><dd>Human approval per destination</dd></div></dl>
        <ErrorNotice error={accounts.error || profiles.error} />
        <DestinationSelector
          profiles={profiles.data ?? []}
          accounts={accounts.data ?? []}
          initialTargets={initial?.targets}
          initialAccountIds={initial?.stage3?.destination_account_ids}
        />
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
        <label className="check"><input type="checkbox" name="review_creative_plan"
          defaultChecked={initial?.generation?.review_creative_plan} />Review the creative plan before generating source code</label>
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
              <option value="hybrid">Hybrid (agent codes, worker renders)</option>
              <option value="self_hosted">Self-managed coding loop (worker renders)</option>
              <option value="cloud">Cloud render (fallback to hybrid)</option>
              <option value="auto">Auto</option>
            </select></Field>
            <Field label="Music & soundscape"><select name="music" defaultValue={initial?.generation?.render.music ?? 'auto'}>
              <option value="auto">Director brief / scene score</option><option value="original">Always synthesize score</option><option value="off">Off</option>
            </select></Field>
          </div>
          <label className="check"><input name="narration" type="checkbox" defaultChecked={initial?.generation?.render.narration ?? true} />Include narration</label>
          <label className="check"><input name="captions" type="checkbox" defaultChecked={initial?.generation?.render.caption ?? true} />Include captions</label>
        </details>
        <details className="data-details"><summary>Multi-agent creative team (LangGraph)</summary>
          <div className="stack">
            <label className="check"><input name="use_langgraph" type="checkbox" checked={useLangGraph} onChange={e => setUseLangGraph(e.target.checked)} />Enable LangGraph multi-agent orchestration (Director, Researcher, Fact Checker, Screenwriter, Storyboard, Audio, Critic)</label>
            {useLangGraph && <div className="form-grid">
              <label className="check"><input name="scene_parallel" type="checkbox" defaultChecked={initial?.execution?.scene_parallel} />Produce &amp; verify scenes in parallel</label>
              <label className="check"><input name="creative_critic" type="checkbox" defaultChecked={initial?.execution?.creative_critic} />Enable multimodal frame critique</label>
              <label className="check"><input name="reference_video_frames" type="checkbox" defaultChecked={initial?.execution?.reference_video_frames} />Send sampled reference video frames to the creative model</label>
              <Field label="Max critic repair cycles"><input name="max_repair_cycles" type="number" min={0} max={3} defaultValue={initial?.execution?.max_repair_cycles ?? 1} /></Field>
            </div>}
            {useLangGraph && <details className="data-details"><summary>Specialist model overrides</summary>
              {modelSpecialists.map(([role, label]) => <SpecialistModelFields key={role} role={role} label={label}
                providers={providers.data ?? []} initial={initial?.agent_model_policy?.[role]} />)}
            </details>}
          </div>
        </details>
      </div>
    </Panel>
    </div>
  </>
}

function videoFromForm(
  form: FormData,
  autonomous = false,
  voiceConfig?: VoiceConfiguration | null,
  speakerCast?: Record<string, SpeakerCastEntry>,
): CreateVideo {
  const width = fieldNumber(form, 'width')
  const targetsRaw = fieldText(form, 'targets_json')
  let parsedTargets: ProductionTargetInput[] | undefined
  if (targetsRaw) {
    try {
      const list = JSON.parse(targetsRaw)
      if (Array.isArray(list) && list.length > 0) parsedTargets = list
    } catch {
      parsedTargets = undefined
    }
  }
  const hasLandscapeOnly = Boolean(
    parsedTargets?.length && parsedTargets.every(t => t.platform === 'linkedin' || (t.platform === 'youtube' && t.surface === 'standard')),
  )
  const effectiveAspect: CreateVideo['aspect_ratio'] = hasLandscapeOnly ? '16:9' : '9:16'
  const effectiveWidth = hasLandscapeOnly ? (width === 720 ? 1280 : 1920) : width
  const effectiveHeight = hasLandscapeOnly ? (width === 720 ? 720 : 1080) : (width === 1080 ? 1920 : 1280)
  const sourceBudgetRaw = fieldText(form, 'source_budget')
  const reasoning = fieldText(form, 'stage1_reasoning_effort')
  const hasCast = speakerCast && Object.keys(speakerCast).length > 0
  const agentModelPolicy = Object.fromEntries(modelSpecialists.flatMap(([role]) => {
    const provider = fieldText(form, `${role}_provider_override`) || 'auto'
    const model = fieldText(form, `${role}_model_override`) || undefined
    const reasoning_effort = (fieldText(form, `${role}_effort_override`) || undefined) as AgentModelOverride['reasoning_effort']
    const cap = fieldText(form, `${role}_max_cost_override`)
    return provider !== 'auto' || model || reasoning_effort || cap
      ? [[role, { provider, model, reasoning_effort, max_cost_usd: cap ? Number(cap) : undefined }]]
      : []
  }))
  return {
    schema_version: '1.0.0',
    entry_mode: autonomous ? 'autonomous' : 'manual',
    ...(form.has('reference_vision') ? { reference_vision: true } : {}),
    ...(form.has('skill_ids') ? { skill_ids: form.getAll('skill_ids').map(String) } : {}),
    topic: autonomous ? undefined : (fieldText(form, 'topic') || undefined),
    brief: fieldText(form, 'brief') || undefined,
    genre: fieldText(form, 'genre') || undefined, audience: fieldText(form, 'audience') || undefined,
    style_id: fieldText(form, 'style_id'), language: fieldText(form, 'language'), region: fieldText(form, autonomous ? 'region' : 'video_region'),
    voice_id: voiceConfig?.voice_id || fieldText(form, 'voice_id') || undefined,
    ...(voiceConfig ? { voice_config: voiceConfig } : {}),
    ...(hasCast ? { speaker_cast: speakerCast } : {}),
    target_duration_seconds: fieldNumber(form, 'duration'), aspect_ratio: effectiveAspect,
    ...(parsedTargets ? { targets: parsedTargets } : {}),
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
      review_creative_plan: form.has('review_creative_plan'),
      timeout_seconds: fieldNumber(form, 'timeout_seconds'), max_iterations: fieldNumber(form, 'max_iterations'), max_cost: fieldNumber(form, 'max_cost'),
      render: {
        width: effectiveWidth, height: effectiveHeight, fps: fieldNumber(form, 'fps'), codec: 'h264',
        concurrency: fieldNumber(form, 'concurrency'), crf: fieldNumber(form, 'crf'),
        narration: form.has('narration'), caption: form.has('captions'),
        music: (fieldText(form, 'music') || 'auto') as 'auto' | 'original' | 'off',
      },
    },
    ...(form.has('use_langgraph') ? {
      execution: {
        workflow_engine: 'langgraph_v1' as const,
        multi_agent_stage1: true,
        reference_vision: form.has('reference_vision'),
        reference_video_frames: form.has('reference_video_frames'),
        scene_parallel: form.has('scene_parallel'),
        creative_critic: form.has('creative_critic'),
        max_repair_cycles: fieldNumber(form, 'max_repair_cycles') ?? 1,
      },
      ...(Object.keys(agentModelPolicy).length ? { agent_model_policy: agentModelPolicy } : {}),
    } : {
      execution: {
        workflow_engine: 'legacy' as const,
      },
    }),
  }
}

function PresetControls({
  onLoad,
  autonomous = false,
  voiceConfig,
  speakerCast,
}: {
  onLoad: (preset: ProductionPreset) => void
  autonomous?: boolean
  voiceConfig?: VoiceConfiguration | null
  speakerCast?: Record<string, SpeakerCastEntry>
}) {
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
          if (form) save.mutate(videoFromForm(new FormData(form), autonomous, voiceConfig, speakerCast))
        }}>Save current settings as preset</button>
      </div>
      <ErrorNotice error={save.error || presets.error} />
      {save.isSuccess && <p role="status">Preset saved.</p>}
    </div>
  </Panel>
}

export function CreatePage() {
  const [params, setParams] = useSearchParams()
  const projectId = params.get('project')
  const actor = useResource<Identity>('/me').data
  const draftScope = actor ? `avs.create.${actor.workspace_id}.${actor.id}.` : undefined
  return <VideoForm key={projectId ?? ''} projectId={projectId} draftScope={draftScope} onProject={id => {
    const next = new URLSearchParams(params)
    next.set('project', id)
    setParams(next, { replace: true })
  }} />
}

function sessionRead<T>(key: string | undefined): T | undefined {
  if (!key) return undefined
  try { return JSON.parse(sessionStorage.getItem(key) ?? 'null') ?? undefined }
  catch { return undefined }
}

function sessionWrite(key: string | undefined, value: unknown) {
  if (!key) return
  try {
    if (value === undefined) sessionStorage.removeItem(key)
    else sessionStorage.setItem(key, JSON.stringify(value))
  } catch {
    // In restricted browsers the on-screen form remains usable.
  }
}

function VideoForm({ projectId, draftScope, onProject }: {
  projectId: string | null; draftScope?: string; onProject: (id: string) => void
}) {
  const [autonomous, setAutonomous] = useState(false)
  const navigate = useNavigate()
  const project = useResource<CreativeProject>(`/projects/${encodeURIComponent(projectId ?? '')}`, { enabled: !!projectId })
  const reused = useLocation().state as { config?: CreateVideo } | null
  const draftKey = draftScope && `${draftScope}${projectId ?? 'new'}`
  const [draft] = useState(() => reused?.config ?? sessionRead<CreateVideo>(draftKey))
  const [loaded, setLoaded] = useState<{ key: number; video: CreateVideo }>()
  const [references, setReferences] = useState(draft?.reference_asset_ids ?? [])
  const [projectName, setProjectName] = useState('')
  const [voiceConfig, setVoiceConfig] = useState<VoiceConfiguration | null>(draft?.voice_config ?? null)
  const [speakerCast, setSpeakerCast] = useState<Record<string, SpeakerCastEntry>>(draft?.speaker_cast ?? {})
  const effectiveVoiceConfig = voiceConfig ?? project.data?.voice_config ?? null
  const effectiveSpeakerCast = Object.keys(speakerCast).length > 0 ? speakerCast : (project.data?.speaker_cast ?? {})
  const form = useRef<HTMLFormElement>(null)
  const preflight = useAction(async (body: CreateVideo) => ({ body: JSON.stringify(body), result: await request<{
    stage1: { provider: string; model: string; reasoning_effort?: string }; stage2: { provider: string; model: string; reasoning_effort?: string }; job_budget_usd: number
    research_standard_rates_usd_per_million?: { input: number; output: number } | null
    reference_delivery?: { asset_id: string; representation: string; reason?: string }[]
  }>('/videos/preflight', { method: 'POST', body }) }))
  const keyFor = useIntentKey()
  const intentKey = (operation: string, body: unknown) => {
    const storageKey = draftKey && `${draftKey}.${operation}`
    const signature = JSON.stringify(body)
    const previous = sessionRead<{ signature: string; key: string }>(storageKey)
    if (previous?.signature === signature) return previous.key
    const key = storageKey ? createIdempotencyKey() : keyFor(body)
    sessionWrite(storageKey, { signature, key })
    return key
  }
  const action = useAction((body: CreateVideo) => request<{ job_id: string }>('/videos', {
    method: 'POST', body, idempotencyKey: intentKey('queue', body),
  }), result => {
    sessionWrite(draftKey, undefined)
    sessionWrite(draftKey && `${draftKey}.queue`, undefined)
    navigate(`/jobs/${encodeURIComponent(result.job_id)}`)
  }, { pending: 'Submitting production…', success: 'Production queued. Follow progress in Activity.' })
  const createProject = useAction((body: { name: string; brief: string; audience: string; language: string; style_id: string }) =>
    request<CreativeProject>('/projects', { method: 'POST', body, idempotencyKey: intentKey('project', body) }), result => {
    if (form.current) sessionWrite(draftScope && `${draftScope}${result.id}`, projectVideo(new FormData(form.current)))
    sessionWrite(draftKey, undefined)
    sessionWrite(draftKey && `${draftKey}.project`, undefined)
    onProject(result.id)
  }, { pending: 'Saving the project…', success: 'Project created. You can attach references.' })
  const projectVideo = (
    fields: FormData, selected = references, voice = effectiveVoiceConfig, cast = effectiveSpeakerCast,
  ): CreateVideo => ({
    ...videoFromForm(fields, false, voice, cast),
    project_id: projectId ?? undefined,
    reference_asset_ids: projectId ? selected : undefined,
  })
  const saveDraft = (selected = references, voice = effectiveVoiceConfig, cast = effectiveSpeakerCast) => {
    if (form.current) sessionWrite(draftKey, projectVideo(new FormData(form.current), selected, voice, cast))
  }
  const latestSave = useRef(saveDraft)
  useLayoutEffect(() => { latestSave.current = saveDraft })
  const quoteMutation = useAction(async (body: CreateVideo) => ({
    body: JSON.stringify(body),
    result: await request<ProductionQuote>('/production-quotes', { method: 'POST', body }),
  }))
  const [quoteCurrent, setQuoteCurrent] = useState('')
  const candidateQuote = quoteMutation.data?.body === quoteCurrent ? quoteMutation.data?.result : undefined
  const quoteRejected = action.error instanceof ApiError && action.error.code?.startsWith('QUOTE_')
  const activeQuote = candidateQuote && !quoteRejected && Date.parse(candidateQuote.expires_at) > Date.now() ? candidateQuote : undefined
  const quoteNeedsRefresh = Boolean(quoteMutation.data && !activeQuote)
  const [preflightCurrent, setPreflightCurrent] = useState('')
  const check = preflight.data?.body === preflightCurrent ? preflight.data?.result : undefined
  const busy = action.isPending || preflight.isPending || createProject.isPending || quoteMutation.isPending
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (event.target !== event.currentTarget || busy) return
    const base = projectVideo(new FormData(event.currentTarget))
    if (quoteMutation.data && (
      !activeQuote || Date.parse(activeQuote.expires_at) <= Date.now() || quoteMutation.data.body !== JSON.stringify(base)
    )) {
      setQuoteCurrent('')
      return
    }
    const body: CreateVideo = activeQuote ? { ...base, quote_id: activeQuote.id, quote_hash: activeQuote.quote_hash } : base
    sessionWrite(draftKey, base)
    action.mutate(body)
  }
  if (projectId && project.isPending) return <Loading />
  if (projectId && project.error) return <ErrorNotice error={project.error} />
  return <>
    <Heading title="Create video" description="Write the brief, attach references and check your production setup." />
    {project.data ? <p>Project <Link to={`/projects/${encodeURIComponent(project.data.id)}`}>{project.data.name}</Link></p>
      : <div className="segmented" aria-label="Creation mode"><button className="button" type="button" aria-pressed={!autonomous} onClick={() => setAutonomous(false)}>Manual brief</button>
        <button className="button" type="button" aria-pressed={autonomous} onClick={() => setAutonomous(true)}>Autopilot</button></div>}
    {autonomous && !projectId ? <Panel title="Discover a topic"><Empty title="Start from a scheduled or one-time rule"
      description="Set the audience and source requirements. Autopilot will propose a topic and use the same review workflow."
      action={<Link className="button primary" to="/autopilot">Configure Autopilot <ArrowUpRight size={15} aria-hidden /></Link>} /></Panel>
      : <form className="stack form-page creator-form" ref={form} onSubmit={submit} onChange={event => {
        if (event.target instanceof Element && event.target.closest('#creation-references')) return
        setPreflightCurrent('')
        setQuoteCurrent('')
        window.requestAnimationFrame(() => latestSave.current())
      }}>
        <nav className="creation-steps" aria-label="Create video steps">
          <a href="#creation-brief"><span>1</span> Brief</a>
          <a href="#creation-references"><span>2</span> References</a>
          <a href="#creation-production"><span>3</span> Production</a>
        </nav>
        <details className="creator-presets"><summary>Production presets</summary><PresetControls
          voiceConfig={effectiveVoiceConfig}
          speakerCast={effectiveSpeakerCast}
          onLoad={preset => {
            const fields = form.current && new FormData(form.current)
            const topic = fields ? fieldText(fields, 'topic') : ''
            const brief = fields ? fieldText(fields, 'brief') : ''
            setVoiceConfig(preset.video.voice_config ?? null)
            setSpeakerCast(preset.video.speaker_cast ?? {})
            setLoaded(previous => ({ key: (previous?.key ?? 0) + 1, video: { ...preset.video, topic, brief } }))
            setPreflightCurrent('')
            const video = { ...preset.video, topic, brief, reference_asset_ids: references }
            sessionWrite(draftKey, video)
          }}
        /></details>
        <ProductionFields
          key={loaded?.key ?? 0}
          initial={loaded?.video ?? draft ?? project.data}
          voiceConfig={effectiveVoiceConfig}
          speakerCast={effectiveSpeakerCast}
          onVoiceConfigChange={value => {
            setVoiceConfig(value); setPreflightCurrent(''); saveDraft(references, value)
          }}
          onSpeakerCastChange={value => {
            setSpeakerCast(value); setPreflightCurrent(''); saveDraft(references, effectiveVoiceConfig, value)
          }}
          referenceStep={<div id="creation-references">{projectId ? <ReferencePicker id={projectId} selected={references}
            initialVision={draft?.reference_vision} onVisionChange={() => { setPreflightCurrent(''); saveDraft() }}
            onSelection={value => { setReferences(value); setPreflightCurrent(''); saveDraft(value) }} />
            : <Panel title="References">
              <div className="panel-body stack">
                <p>Save a project to attach images, audio or short clips. You can also continue with a brief alone.</p>
                <Field label="Project name" hint="Leave blank to use the topic as the project name."><input
                  value={projectName} onChange={event => setProjectName(event.target.value)} maxLength={160}
                  disabled={createProject.isPending} /></Field>
                <ErrorNotice error={createProject.error} />
                <div className="actions"><button type="button" className="button" disabled={busy} onClick={() => {
                  if (!form.current) return
                  const video = projectVideo(new FormData(form.current))
                  createProject.mutate({
                    name: projectName.trim() || video.topic?.slice(0, 160) || 'Untitled video',
                    brief: video.brief ?? '', audience: video.audience || 'General audience',
                    language: video.language || 'en', style_id: video.style_id,
                  })
                }}>{createProject.isPending ? 'Saving project…' : 'Create project for references'}</button></div>
              </div>
            </Panel>}</div>}
        />
        <ErrorNotice error={action.error || preflight.error || quoteMutation.error} />
        {quoteNeedsRefresh && <p className="notice attention" role="status">Calculate a fresh cost quote to authorize the current production settings.</p>}
        {activeQuote && <section className="quote-card" aria-label="Estimated production quote">
          <div className="list-row">
            <strong>Production cost quote</strong>
            <Status value={activeQuote.confidence} />
          </div>
          <div className="kpi-strip">
            <div><small>Low estimate</small><strong>USD {activeQuote.low_usd.toFixed(2)}</strong></div>
            <div><small>Expected estimate</small><strong>USD {activeQuote.expected_usd.toFixed(2)}</strong></div>
            <div><small>Conservative estimate</small><strong>USD {activeQuote.conservative_usd.toFixed(2)}</strong></div>
            <div><small>Shared vs incremental</small><strong>USD {activeQuote.shared_expected_usd.toFixed(2)} + USD {activeQuote.incremental_expected_usd.toFixed(2)}</strong></div>
          </div>
          <small>
            Selected models: Stage 1 {activeQuote.model_policy.stage1.provider}/{activeQuote.model_policy.stage1.model} · Stage 2 {activeQuote.model_policy.stage2.provider}/{activeQuote.model_policy.stage2.model}.
            {' '}{activeQuote.targets.length} target{activeQuote.targets.length === 1 ? '' : 's'} ({activeQuote.assumptions.unique_renders_count ?? activeQuote.targets.length} unique render{(activeQuote.assumptions.unique_renders_count ?? activeQuote.targets.length) === 1 ? '' : 's'}).
          </small>
          {activeQuote.ceiling_usd != null && <small>Queueing authorizes up to USD {activeQuote.ceiling_usd.toFixed(2)} for this video.</small>}
          {activeQuote.assumptions.lower_cost_comparison && <div className="notice">
            <span>Lower-cost alternative ({activeQuote.assumptions.lower_cost_comparison.stage1_model} + {activeQuote.assumptions.lower_cost_comparison.stage2_model}): ~USD {activeQuote.assumptions.lower_cost_comparison.expected_usd.toFixed(2)} (saves USD {activeQuote.assumptions.lower_cost_comparison.savings_usd.toFixed(2)})</span>
          </div>}
          {activeQuote.unknown_components.length > 0 && <div className="notice attention stack">
            <strong>Pricing disclosures</strong>
            {activeQuote.unknown_components.map((u, i) => <small key={i}>{u.stage}: {u.reason}</small>)}
          </div>}
        </section>}
        {check && <div className="notice good stack" role="status">
          <strong>Setup check passed</strong>
          <div>Research: {words(check.stage1.provider)} / {check.stage1.model}{check.stage1.reasoning_effort ? ` / ${check.stage1.reasoning_effort} effort` : ''}</div>
          <div>Coding: {words(check.stage2.provider)} / {check.stage2.model}{check.stage2.reasoning_effort ? ` / ${check.stage2.reasoning_effort} effort` : ''}</div>
          <div>Job cap: USD {check.job_budget_usd.toFixed(2)}. Managed write access is verified during production.</div>
          {Boolean(check.reference_delivery?.length) && <div>
            {check.reference_delivery?.filter(item => ['image', 'video_frames'].includes(item.representation)).length} visual attachments eligible.
            {' '}{check.reference_delivery?.filter(item => item.representation === 'text_observations').length} references use text observations.
          </div>}
          {check.research_standard_rates_usd_per_million && <div>Standard research rate per million tokens:
            USD {check.research_standard_rates_usd_per_million.input.toFixed(2)} input and
            USD {check.research_standard_rates_usd_per_million.output.toFixed(2)} output.</div>}
        </div>}
        <p className="muted">A production with plan review enabled pauses after the agent creates the plan. Follow the production in Activity.</p>
        <div className="form-actions">
          <button className="button" type="button" disabled={busy}
            onClick={() => {
              if (!form.current?.reportValidity()) return
              const body = projectVideo(new FormData(form.current))
              action.reset()
              setQuoteCurrent(JSON.stringify(body))
              quoteMutation.mutate(body)
            }}>
            {quoteMutation.isPending ? 'Estimating…' : 'Calculate cost quote'}
          </button>
          <button className="button" type="button" disabled={busy}
            onClick={() => {
              if (!form.current?.reportValidity()) return
              const body = projectVideo(new FormData(form.current))
              setPreflightCurrent(JSON.stringify(body))
              preflight.mutate(body)
            }}>
            {preflight.isPending ? 'Checking…' : 'Check setup'}
          </button>
          <button className="button primary" disabled={busy || quoteNeedsRefresh}><Clapperboard size={17} aria-hidden />{action.isPending ? 'Queuing…' : 'Queue video'}</button>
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
  const [voiceConfig, setVoiceConfig] = useState<VoiceConfiguration | null>(rule?.video?.voice_config ?? null)
  const [speakerCast, setSpeakerCast] = useState<Record<string, SpeakerCastEntry>>(rule?.video?.speaker_cast ?? {})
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
      max_age_hours: fieldNumber(form, 'max_age_hours'), min_sources: fieldNumber(form, 'min_sources'),
      video: videoFromForm(form, true, voiceConfig, speakerCast),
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
    <PresetControls
      autonomous
      voiceConfig={voiceConfig}
      speakerCast={speakerCast}
      onLoad={preset => {
        setVoiceConfig(preset.video.voice_config ?? null)
        setSpeakerCast(preset.video.speaker_cast ?? {})
        setLoaded(previous => ({ key: (previous?.key ?? 0) + 1, video: preset.video }))
      }}
    />
    <ProductionFields
      autonomous
      key={loaded?.key ?? 0}
      initial={loaded?.video ?? rule?.video}
      voiceConfig={voiceConfig}
      speakerCast={speakerCast}
      onVoiceConfigChange={setVoiceConfig}
      onSpeakerCastChange={setSpeakerCast}
    />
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
