import { ArrowUpRight, Plug, RefreshCw, Save } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { request, safeExternal } from './api'
import type { Account, CodingEffort, Connection, Identity, ModelPreferences, OperationsCapacitySnapshot, Provider, Publication, ResearchEffort } from './api'
import { can, DataDetails, dateTime, Empty, ErrorNotice, Field, fieldNumber, fieldText, Heading, Loading, Panel, Status, useAction, useResource, words } from './ui'

function ConnectionEditor({ provider, close }: { provider: Provider; close: () => void }) {
  const client = useQueryClient()
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<unknown>()
  const isSelfHosted = provider.provider_id === 'self_hosted_kokoro'
  const isAzure = provider.provider_id === 'azure_speech'
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const formElement = event.currentTarget
    const fields = new FormData(formElement)
    const credentials: Record<string, string> = {}
    for (const field of ['api_key', 'agent_id', 'environment_id', 'region', 'endpoint_url', 'auth_token']) {
      const value = fieldText(fields, field)
      if (value) credentials[field] = value
    }
    setError(undefined)
    setPending(true)
    try {
      await request('/connections', { method: 'POST', body: { provider_id: provider.provider_id, credentials } })
      formElement.reset()
      await client.invalidateQueries({ queryKey: ['studio'] })
      close()
    } catch (issue) {
      formElement.reset()
      setError(issue)
    } finally {
      setPending(false)
    }
  }
  return <form className="stack connection-editor" onSubmit={submit}>
    {isSelfHosted ? <>
      <Field label="Allowlisted inference endpoint URL" hint="Must appear in STUDIO_SELF_HOSTED_TTS_ALLOWLIST (e.g. http://127.0.0.1:8880).">
        <input type="url" name="endpoint_url" autoComplete="off" placeholder="http://127.0.0.1:8880" required />
      </Field>
      <Field label="Optional local bearer token" hint="Never reuse a cloud API key here.">
        <input type="password" name="auth_token" autoComplete="off" />
      </Field>
    </> : <Field label="API key"><input type="password" name="api_key" autoComplete="off" required /></Field>}
    {isAzure && <Field label="Azure region" hint="e.g. eastus, westeurope, centralindia">
      <input name="region" autoComplete="off" pattern="[a-z0-9-]{2,40}" required />
    </Field>}
    {provider.provider_id === 'claude_managed' && <div className="form-grid">
      <Field label="Agent ID"><input name="agent_id" autoComplete="off" /></Field>
      <Field label="Environment ID"><input name="environment_id" autoComplete="off" /></Field>
    </div>}
    <ErrorNotice error={error} />
    <div className="actions"><button className="button primary compact" disabled={pending}>{pending ? 'Saving…' : 'Save connection'}</button>
      <button type="button" className="button compact" onClick={close}>Close</button></div>
  </form>
}

function ModelPreferenceFields({ stage, providers, value }: {
  stage: 'stage1' | 'stage2'; providers: Provider[]; value: ModelPreferences['stage1'] | ModelPreferences['stage2']
}) {
  const [provider, setProvider] = useState(value?.provider ?? '')
  const [model, setModel] = useState(value?.model ?? '')
  const available = providers.filter(item => item.stage === (stage === 'stage1' ? 'research' : 'production')
    && item.status.toLowerCase() !== 'unsupported')
  const selected = available.find(item => item.provider_id === provider)
  const effortByModel = selected?.limits?.model_reasoning_efforts ?? {}
  const models = new Set(Object.keys(effortByModel))
  for (const item of selected?.models ?? []) {
    const id = typeof item === 'string' ? item : item.id ?? item.model_id
    if (id) models.add(id)
  }
  return <div className="stack">
    <Field label={stage === 'stage1' ? 'Research and story default' : 'Video coding default'}>
      <select name={stage} value={provider} onChange={event => { setProvider(event.target.value); setModel('') }}>
        <option value="">Use automatic routing</option>
        {available.map(item => <option key={item.provider_id} value={item.provider_id}>{item.label}</option>)}
      </select>
    </Field>
    {provider && <Field label="Model ID" hint="Choose a listed model or enter the exact ID from your provider account.">
      <input name={`${stage}_model`} value={model} onChange={event => setModel(event.target.value)}
        list={`${stage}_preference_models`} maxLength={128} required />
      <datalist id={`${stage}_preference_models`}>{[...models].map(id => <option key={id} value={id} />)}</datalist>
    </Field>}
    {effortByModel[model]?.length > 0 && <Field key={model}
      label={stage === 'stage2' ? 'Coding agent reasoning effort' : 'Research and story reasoning effort'}>
      <select name={`${stage}_effort`} defaultValue={value?.model === model ? value.reasoning_effort ?? '' : ''}>
        <option value="">Provider default</option>
        {effortByModel[model].map(effort => <option key={effort} value={effort}>{words(effort)}</option>)}
      </select>
    </Field>}
  </div>
}

function WorkspaceModels({ value, providers }: { value: ModelPreferences; providers: Provider[] }) {
  const save = useAction((body: ModelPreferences) => request('/model-preferences', { method: 'PUT', body }))
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const fields = new FormData(event.currentTarget)
    const stage1 = fieldText(fields, 'stage1')
    const stage2 = fieldText(fields, 'stage2')
    save.mutate({
      stage1: stage1 ? {
        provider: stage1, model: fieldText(fields, 'stage1_model'),
        reasoning_effort: (fieldText(fields, 'stage1_effort') || null) as ResearchEffort | null,
      } : null,
      stage2: stage2 ? {
        provider: stage2, model: fieldText(fields, 'stage2_model'),
        reasoning_effort: (fieldText(fields, 'stage2_effort') || null) as CodingEffort | null,
      } : null,
    })
  }
  return <Panel title="Workspace model defaults">
    <form className="panel-body stack" onSubmit={submit}>
      <p className="muted">These defaults apply when you create a job or Autopilot submits one. A job can override the defaults.</p>
      <div className="form-grid">
        <ModelPreferenceFields stage="stage1" providers={providers} value={value.stage1} />
        <ModelPreferenceFields stage="stage2" providers={providers} value={value.stage2} />
      </div>
      <ErrorNotice error={save.error} />
      {save.isSuccess && <p role="status">Model defaults saved.</p>}
      <div className="actions"><button className="button primary compact" disabled={save.isPending}>Save model defaults</button></div>
    </form>
  </Panel>
}

export function ConnectionsPage() {
  const providers = useResource<Provider[]>('/providers')
  const connections = useResource<Connection[]>('/connections')
  const modelPreferences = useResource<ModelPreferences>('/model-preferences')
  const [editing, setEditing] = useState('')
  const [disconnecting, setDisconnecting] = useState('')
  const action = useAction(({ id, operation }: { id: string; operation: 'test' | 'disconnect' }) =>
    request<Partial<Provider>>(`/connections/${encodeURIComponent(id)}${operation === 'test' ? '/test' : ''}`, { method: operation === 'test' ? 'POST' : 'DELETE' }),
  () => setDisconnecting(''))

  const renderProviderCard = (provider: Provider) => {
    const connection = connections.data?.find(item => item.provider_id === provider.provider_id)
    const publisher = provider.stage === 'publish'
    const isLocalSystem = provider.provider_id === 'local_system' || provider.provider_id === 'edge_tts'
    const documentation = safeExternal(provider.documentation_url)
    const verification = provider.verification
    const testResult = action.variables?.id === connection?.id && action.variables?.operation === 'test' ? action.data : undefined
    return <Panel title={provider.label} key={provider.provider_id} actions={<Status value={connection?.status ?? provider.status} />}>
      <div className="panel-body stack">
        <p className="muted">{words(String(provider.stage))}{provider.reason && ` · ${provider.reason}`}</p>
        {provider.credential_source === 'environment' && <small>Uses workspace-scoped environment credentials</small>}
        {provider.credential_source === 'workspace_shared' && <small>Shares workspace vendor key; speech entitlement must be tested separately</small>}
        {provider.models?.length > 0 && <small>{provider.models.length} models listed by the last probe</small>}
        {typeof provider.voices_count === 'number' && <small>{provider.voices_count} accessible voices discovered</small>}
        {provider.limits?.default_model && <small>Application default: {provider.limits.default_model}</small>}
        {provider.limits?.hardware_requirements && <small>Runtime: {provider.limits.hardware_requirements}</small>}
        {provider.limits?.cost_disclaimer && <small>{provider.limits.cost_disclaimer}</small>}
        {verification && <div className="within-field">
          <Status value={verification.credentials_present ? 'configured' : 'not_connected'} /> <small>Credentials</small>
          <Status value={verification.auth_verified ? 'ready' : 'untested'} /> <small>Auth</small>
          <Status value={verification.models_accessible ? 'ready' : 'untested'} /> <small>Models</small>
          {provider.stage === 'speech' && <><Status value={verification.voice_discovery_ok ? 'ready' : 'untested'} /> <small>Voices</small></>}
        </div>}
        {(connection?.last_verified_at || provider.last_verified_at) && (
          <small>Last checked {dateTime(connection?.last_verified_at ?? provider.last_verified_at)}</small>
        )}
        {testResult?.status && <p className={`notice ${testResult.status.toLowerCase() === 'ready' ? 'good' : 'attention'}`} role="status">
          {testResult.status.toLowerCase() === 'ready' ? 'Connection check passed.' : testResult.reason || words(testResult.status)}
        </p>}
        <DataDetails title="Provider capabilities" value={provider.supports} />
        {documentation && <a href={documentation} target="_blank" rel="noreferrer">Provider setup documentation</a>}
        {publisher && provider.status !== 'unsupported' && <Link to="/publishing">Publishing account setup</Link>}
        {editing === provider.provider_id ? <ConnectionEditor provider={provider} close={() => setEditing('')} /> : <div className="actions">
          {!publisher && !isLocalSystem && provider.status.toLowerCase() !== 'unsupported' && (
            <button type="button" className="button compact" onClick={() => setEditing(provider.provider_id)}>
              <Plug size={15} aria-hidden />{connection ? 'Update credentials' : 'Connect'}
            </button>
          )}
          {connection && <>
            <button type="button" className="button compact" disabled={action.isPending} onClick={() => action.mutate({ id: connection.id, operation: 'test' })}>
              <RefreshCw size={14} aria-hidden />{action.isPending && action.variables?.id === connection.id && action.variables.operation === 'test' ? 'Testing connection…' : 'Test connection'}
            </button>
            <button type="button" className="button compact danger" onClick={() => setDisconnecting(connection.id)}>Disconnect</button>
          </>}
        </div>}
        {connection && disconnecting === connection.id && <div className="notice danger">
          <span>Disconnect {provider.label} from this workspace?</span><div className="actions">
            <button type="button" className="button compact danger" disabled={action.isPending} onClick={() => action.mutate({ id: connection.id, operation: 'disconnect' })}>Confirm disconnect</button>
            <button type="button" className="button compact" onClick={() => setDisconnecting('')}>Keep connection</button>
          </div>
        </div>}
      </div>
    </Panel>
  }

  const coreProviders = providers.data?.filter(p => p.stage !== 'speech' && p.stage !== 'video_generation') ?? []
  const videoGenProviders = providers.data?.filter(p => p.stage === 'video_generation') ?? []
  const speechProviders = providers.data?.filter(p => p.stage === 'speech') ?? []

  return <>
    <Heading title="Connections" description="Verify model access, direct video generation, speech & voice providers, managed agents, and provider capabilities." />
    {(providers.isPending || connections.isPending) && <Loading />}
    <ErrorNotice error={providers.error || connections.error || action.error} />
    <ErrorNotice error={modelPreferences.error} />
    {modelPreferences.data && providers.data && <WorkspaceModels value={modelPreferences.data} providers={providers.data} />}
    {providers.data?.length === 0 && <Empty title="No provider registrations" />}
    {coreProviders.length > 0 && <>
      <h2>Research, coding &amp; publishing</h2>
      <div className="connection-grid">{coreProviders.map(renderProviderCard)}</div>
    </>}
    {videoGenProviders.length > 0 && <>
      <h2 style={{ marginTop: 24 }}>Direct AI video generation</h2>
      <div className="connection-grid">{videoGenProviders.map(renderProviderCard)}</div>
    </>}
    {speechProviders.length > 0 && <>
      <h2 style={{ marginTop: 24 }}>Speech &amp; voice models</h2>
      <div className="connection-grid">{speechProviders.map(renderProviderCard)}</div>
    </>}
  </>
}

export function PublishingPage({ user }: { user: Identity }) {
  const [params] = useSearchParams()
  const oauthPlatform = params.get('oauth_platform')
  const oauthError = params.get('oauth_error')
  const platformLabel = oauthPlatform === 'youtube' ? 'YouTube' : oauthPlatform === 'instagram' ? 'Instagram' : null
  const providerList = useResource<Provider[]>('/providers')
  const accounts = useResource<Account[]>('/publish-accounts')
  const publications = useResource<Publication[]>('/publications', { poll: 5000 })
  const action = useAction((id: string) => request(`/publications/${encodeURIComponent(id)}/retry`, { method: 'POST' }))
  const [disconnecting, setDisconnecting] = useState('')
  const connect = useAction(async (platform: 'youtube' | 'instagram') => {
    const result = await request<{ authorization_url: string }>(`/publish-accounts/${platform}/connect`, { method: 'POST' })
    const url = new URL(result.authorization_url)
    const expectedOrigin = platform === 'youtube' ? 'https://accounts.google.com' : 'https://www.instagram.com'
    if (url.origin !== expectedOrigin) throw new Error(`Studio received an invalid ${words(platform)} authorization URL.`)
    window.location.assign(url.href)
  })
  const disconnect = useAction((id: string) => request(`/publish-accounts/${encodeURIComponent(id)}`, { method: 'DELETE' }), () => setDisconnecting(''))
  const canPublish = can(user, 'publisher')
  const issueMessages: Record<string, string> = {
    YOUTUBE_CHANNEL_REQUIRED: 'Choose a Google account with access to exactly one YouTube channel.',
    YOUTUBE_PERMISSION_REQUIRED: 'Authorize both YouTube read and upload access, including offline access.',
    YOUTUBE_OAUTH_STATE: 'The YouTube authorization was canceled or expired. Start again in this browser.',
    INSTAGRAM_ACCOUNT_INELIGIBLE: 'Sign in to an eligible Instagram Business or Creator account.',
    INSTAGRAM_PERMISSION_REQUIRED: 'Authorize both basic account access and content publishing.',
    INSTAGRAM_OAUTH_STATE: 'The Instagram authorization was canceled or expired. Start again in this browser.',
  }
  return <>
    <Heading title="Publishing" description="Inspect scheduled and confirmed deliveries to approved accounts." />
    <div className="stack">
      {platformLabel && oauthError && <div className="notice danger" role="alert">
        {issueMessages[oauthError] ?? `${platformLabel} could not authorize the destination. Check the app setup and try again.`}
      </div>}
      {platformLabel && params.get('oauth_result') === 'authorized' &&
        <p className="notice good" role="status">Check the destination account listed below to confirm the channel you authorized.</p>}
      {can(user) && <Panel title="Publishing setup"><div className="panel-body stack">
        <ErrorNotice error={providerList.error} />
        <details className="data-details"><summary>YouTube setup</summary>
          <ol>
            <li>Enable YouTube Data API v3, configure the consent screen, and create a Web application OAuth client in Google Cloud.</li>
            <li>Register the app’s public URL with <code>/api/v1/publish-accounts/youtube/callback</code> appended. Set <code>GOOGLE_OAUTH_CLIENT_ID</code> and <code>GOOGLE_OAUTH_CLIENT_SECRET</code> on the backend.</li>
            <li>Use Connect YouTube and grant upload and read access for the intended channel.</li>
          </ol>
          <a href="https://developers.google.com/youtube/data/guides/authentication" target="_blank" rel="noreferrer">YouTube authorization guide</a>
          {providerList.data?.find(item => item.provider_id === 'youtube')?.reason &&
            <p>{providerList.data.find(item => item.provider_id === 'youtube')?.reason}</p>}
        </details>
        <details className="data-details"><summary>Instagram setup</summary>
          <ol>
            <li>Use an Instagram Business or Creator account and configure Instagram Login in the Meta app dashboard. Add eligible test accounts or obtain the required permissions for your deployment.</li>
            <li>Register the app’s public HTTPS URL with <code>/api/v1/publish-accounts/instagram/callback</code> appended. Set <code>INSTAGRAM_APP_ID</code> and <code>INSTAGRAM_APP_SECRET</code> on the backend.</li>
            <li>Use Connect Instagram and grant basic account access and content publishing permissions.</li>
          </ol>
          <a href="https://www.postman.com/meta/instagram/collection/6yqw8pt/instagram-api" target="_blank" rel="noreferrer">Meta Instagram API reference</a>
          {providerList.data?.find(item => item.provider_id === 'instagram')?.reason &&
            <p>{providerList.data.find(item => item.provider_id === 'instagram')?.reason}</p>}
        </details>
      </div></Panel>}
      <Panel title="Destination accounts" actions={can(user) && <div className="actions">
        <button type="button" className="button compact" disabled={connect.isPending} onClick={() => connect.mutate('youtube')}><Plug size={15} aria-hidden />Connect YouTube</button>
        <button type="button" className="button compact" disabled={connect.isPending} onClick={() => connect.mutate('instagram')}><Plug size={15} aria-hidden />Connect Instagram</button>
      </div>}>
        {accounts.isPending && <Loading />}
        <ErrorNotice error={accounts.error || connect.error || disconnect.error} />
        {accounts.data && (accounts.data.length ? <div className="panel-body stack">
          {accounts.data.map(account => <div className="stack" key={account.id}>
            <div className="list-row">
              <div><strong>{account.label ?? account.name ?? account.id}</strong><p>{words(account.platform ?? account.provider ?? 'Destination')}</p>{account.reason && <small>{account.reason}</small>}</div>
              <Status value={account.status} />
              {can(user) && <button type="button" className="button compact danger" onClick={() => setDisconnecting(account.id)}>Disconnect</button>}
            </div>
            {disconnecting === account.id && <div className="notice danger"><span>Disconnect this publishing account?</span><div className="actions">
              <button type="button" className="button danger compact" disabled={disconnect.isPending} onClick={() => disconnect.mutate(account.id)}>Confirm disconnect</button>
              <button type="button" className="button compact" onClick={() => setDisconnecting('')}>Keep account</button>
            </div></div>}
          </div>)}
        </div> : <Empty title="No publishing accounts connected" description="A workspace administrator must configure an authorized destination before scheduling a release." />)}
      </Panel>
      <Panel title="Publication activity">
        {publications.isPending && <Loading />}
        <ErrorNotice error={publications.error || action.error} />
        {publications.data && (publications.data.length ? <div className="table-scroll"><table>
          <thead><tr><th scope="col">Destination</th><th scope="col">Status</th><th scope="col">Scheduled for</th><th scope="col">Outcome</th></tr></thead>
          <tbody>{publications.data.map(publication => {
            const linkedJob = publication.job_id && `/jobs/${encodeURIComponent(publication.job_id)}`
            const remote = safeExternal(publication.remote_url)
            return <tr key={publication.id}><th scope="row">{words(publication.platform ?? 'Destination')}{linkedJob && <small><Link to={linkedJob}>Open video</Link></small>}</th>
              <td><Status value={publication.status} /></td><td>{dateTime(publication.scheduled_at)}</td>
              <td>{remote && <a className="text-link" href={remote} target="_blank" rel="noreferrer">View post <ArrowUpRight size={14} aria-hidden /></a>}
                {publication.remote_post_id && <small>{publication.remote_post_id}</small>}
                <ErrorNotice error={publication.last_error} />
                {canPublish && ['failed', 'temporarily_failed'].includes(publication.status) &&
                  <button type="button" className="button compact" disabled={action.isPending} onClick={() => action.mutate(publication.id)}>Retry delivery</button>}
              </td></tr>
          })}</tbody>
        </table></div> : <Empty title="No publication records" description="Approved videos with connected destinations can be queued from their review detail." />)}
      </Panel>
    </div>
  </>
}

type Settings = {
  paused: boolean
  max_concurrent_jobs: number
  max_daily_spend: number
  dual_approval: boolean
  session_budget_warning_percent?: number
  allow_voice_cloning?: boolean
}
type Audit = { id: string; created_at?: string; action?: string; actor_id?: string; details?: unknown }

function AddWorkspaceMember() {
  const [result, setResult] = useState<Identity>()
  const [error, setError] = useState<unknown>()
  const [pending, setPending] = useState(false)
  const client = useQueryClient()
  const add = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const element = event.currentTarget
    const values = new FormData(element)
    const roles = values.getAll('roles')
    setResult(undefined)
    setError(undefined)
    if (!roles.length) {
      setError('Select at least one workspace role.')
      return
    }
    setPending(true)
    try {
      const user = await request<Identity>('/settings/members', {
        method: 'POST', body: { email: fieldText(values, 'email'), password: String(values.get('password') ?? ''), roles },
      })
      setResult(user)
      element.reset()
      void client.invalidateQueries({ queryKey: ['studio', '/audit'] })
    } catch (issue) {
      const password = element.elements.namedItem('password')
      if (password instanceof HTMLInputElement) password.value = ''
      setError(issue)
    } finally {
      setPending(false)
    }
  }
  return <Panel title="Add workspace member"><form className="panel-body stack" onSubmit={add}>
    <div className="form-grid">
      <Field label="Member email"><input name="email" type="email" autoComplete="off" maxLength={254} required /></Field>
      <Field label="Initial password" hint="Use at least 14 characters."><input name="password" type="password" autoComplete="new-password" minLength={14} maxLength={256} required /></Field>
    </div>
    <fieldset className="field-box"><legend>Roles</legend>{['viewer', 'producer', 'reviewer', 'publisher', 'admin'].map(role =>
      <label className="check" key={role}><input type="checkbox" name="roles" value={role} defaultChecked={role === 'viewer'} />{words(role)}</label>,
    )}</fieldset>
    <ErrorNotice error={error} />
    {result && <div role="status" className="notice good">Added {result.email}.</div>}
    <div className="actions"><button className="button primary" disabled={pending}>Add member</button></div>
  </form></Panel>
}

function WorkspaceSettings({ value }: { value: Settings }) {
  const action = useAction((body: Settings) => request('/settings', { method: 'PATCH', body }))
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const values = new FormData(event.currentTarget)
    action.mutate({
      paused: values.has('paused'), dual_approval: values.has('dual_approval'),
      allow_voice_cloning: values.has('allow_voice_cloning'),
      max_concurrent_jobs: fieldNumber(values, 'max_concurrent_jobs'), max_daily_spend: fieldNumber(values, 'max_daily_spend'),
      session_budget_warning_percent: fieldNumber(values, 'session_budget_warning_percent'),
    })
  }
  return <div className="panel-body stack">
    <form onSubmit={submit} className="stack">
      <label className="check"><input name="paused" type="checkbox" defaultChecked={value.paused} />Pause new workspace work</label>
      <label className="check"><input name="dual_approval" type="checkbox" defaultChecked={value.dual_approval} />Require two authorized reviewers</label>
      <label className="check"><input name="allow_voice_cloning" type="checkbox" defaultChecked={value.allow_voice_cloning} />Allow consent-verified identifiable voice cloning</label>
      <Field label="Maximum videos processed at once" hint="Caps active simultaneous video builds in this workspace so cost and queue speed stay predictable."><input name="max_concurrent_jobs" type="number" min={1} max={8} defaultValue={value.max_concurrent_jobs} required /></Field>
      <Field label="Daily spend limit (USD)"><input name="max_daily_spend" type="number" min={0.01} max={1000} step="0.01" defaultValue={value.max_daily_spend} required /></Field>
      <Field label="Coding session budget warning (%)"><input name="session_budget_warning_percent" type="number"
        min={1} max={100} defaultValue={value.session_budget_warning_percent ?? 80} required /></Field>
      <ErrorNotice error={action.error} />
      {action.isSuccess && <div className="notice good" role="status">Workspace settings saved.</div>}
      <div className="actions"><button className="button primary" disabled={action.isPending}><Save size={16} aria-hidden />{action.isPending ? 'Saving settings…' : 'Save settings'}</button></div>
    </form>
    <DataDetails title="Current workspace policy" value={value} />
  </div>
}

export function OperationsPage() {
  const settings = useResource<Settings>('/settings')
  const capacity = useResource<OperationsCapacitySnapshot>('/operations/capacity', { poll: 5000 })
  const health = useResource<Record<string, unknown>>('/health/ready', { poll: 15000 })
  const audit = useResource<Audit[]>('/audit')
  const cap = capacity.data && typeof capacity.data === 'object' && 'workspace_max_concurrent_jobs' in capacity.data ? capacity.data : undefined

  return <>
    <Heading title="Settings & Operations" description="Manage concurrency, spending caps, live worker queue capacity, and operational health." />
    <div className="stack">
      {cap && <Panel title="Live capacity & production queue">
        <div className="panel-body stack">
          <div className="kpi-strip">
            <div className="kpi-card"><small>Videos running now</small><strong>{cap.workspace_active_jobs} / {cap.workspace_max_concurrent_jobs}</strong><small>{cap.workspace_queued_jobs} waiting in queue</small></div>
            <div className="kpi-card"><small>Render slots in use</small><strong>{cap.active_render_leases} / {cap.max_render_concurrency}</strong><small>{cap.active_scene_tasks} active scene workers</small></div>
            <div className="kpi-card"><small>Active budget held</small><strong>USD {(cap.in_flight_budget_exposure_usd ?? 0).toFixed(2)}</strong><small>{cap.pending_publications} pending publications</small></div>
            <div className="kpi-card"><small>Global system capacity</small><strong>{cap.global_active_jobs} / {cap.global_max_jobs}</strong><small>{cap.host_cpu_count} host CPUs available</small></div>
          </div>
          {cap.queue.length > 0 && <div className="table-scroll"><table>
            <thead><tr><th scope="col">Job</th><th scope="col">Status</th><th scope="col">Queue pos</th><th scope="col">Budget hold</th></tr></thead>
            <tbody>{cap.queue.map(q => <tr key={q.job_id}>
              <th scope="row"><Link to={`/jobs/${encodeURIComponent(q.job_id)}`}>{q.topic}</Link></th>
              <td><Status value={q.status} /></td>
              <td>{q.leased ? 'Running' : (q.queue_position ?? '—')}</td>
              <td>USD {(q.reserved_usd ?? 0).toFixed(2)}</td>
            </tr>)}</tbody>
          </table></div>}
        </div>
      </Panel>}
      <Panel title="Workspace policy">
        {settings.isPending && <Loading />}
        <ErrorNotice error={settings.error} />
        {settings.data && <WorkspaceSettings value={settings.data} />}
      </Panel>
      <AddWorkspaceMember />
      <Panel title="System health">
        {health.isPending && <Loading />}
        <ErrorNotice error={health.error} />
        {health.data && <div className="panel-body"><DataDetails title="Readiness report" value={health.data} /></div>}
      </Panel>
      <Panel title="Audit log">
        {audit.isPending && <Loading />}
        <ErrorNotice error={audit.error} />
        {audit.data && (audit.data.length ? <div className="panel-body stack">{audit.data.map(entry => <article className="evidence" key={entry.id}>
          <strong>{words(entry.action ?? 'Recorded action')}</strong><small>{dateTime(entry.created_at)}{entry.actor_id && ` by ${entry.actor_id}`}</small>
          <DataDetails title="Audit details" value={entry.details} />
        </article>)}</div> : <Empty title="No recorded audit events" />)}
      </Panel>
    </div>
  </>
}
