import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { request } from './api'
import type { UsageForecastResponse, UsageResponse, UsageScenarioResponse } from './api'
import { amount, dateTime, Empty, ErrorNotice, Field, Heading, Loading, Panel, recordedCost, useAction, useResource, words } from './ui'

const usd = (value: number | null | undefined, digits = 2) =>
  typeof value === 'number' && Number.isFinite(value) ? `USD ${value.toFixed(digits)}` : 'Unavailable'

const basisLabels = {
  provider_reported: 'Provider-reported charges',
  observed: 'Recorded observed cost',
  estimated: 'Recorded estimated cost',
}

export function UsagePage() {
  const [filters, setFilters] = useSearchParams()
  const query = filters.toString()
  const usage = useResource<UsageResponse>(`/usage${query ? `?${query}` : ''}`, { poll: 15_000 })
  const result = usage.data
  const projectId = filters.get('project_id')
  const [tz, setTz] = useState(() => Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC')
  const forecast = useResource<UsageForecastResponse>(`/usage/forecast?tz=${encodeURIComponent(tz)}${projectId ? `&project_id=${encodeURIComponent(projectId)}` : ''}`, { poll: 15_000 })
  const [simVideosPerDay, setSimVideosPerDay] = useState(2)
  const [simDuration, setSimDuration] = useState(45)
  const [simPlatforms, setSimPlatforms] = useState<('instagram_reels' | 'youtube_shorts' | 'youtube_standard')[]>(['instagram_reels', 'youtube_shorts'])
  const [simStage1Model, setSimStage1Model] = useState('gpt-5.4-mini')
  const [simStage2Model, setSimStage2Model] = useState('gpt-6-sol')
  const [simRetryRate, setSimRetryRate] = useState(0.15)
  const scenario = useAction(() => {
    const targetDefs = simPlatforms.map(p => p === 'instagram_reels'
      ? { platform: 'instagram', surface: 'reels', export_only: true }
      : p === 'youtube_shorts' ? { platform: 'youtube', surface: 'shorts', export_only: true }
        : { platform: 'youtube', surface: 'standard', export_only: true })
    return request<UsageScenarioResponse>('/usage/scenarios', {
      method: 'POST',
      body: {
        videos_per_day: simVideosPerDay,
        duration_seconds: simDuration,
        targets: targetDefs,
        stage1_provider: simStage1Model.startsWith('claude') ? 'anthropic' : simStage1Model.startsWith('gemini') ? 'gemini' : 'openai',
        stage1_model: simStage1Model,
        stage2_provider: simStage2Model.startsWith('claude') ? 'claude_managed' : 'openai_agents',
        stage2_model: simStage2Model,
        retry_rate: simRetryRate,
      },
    })
  })
  const fc = forecast.data && typeof forecast.data === 'object' && 'kpis' in forecast.data && forecast.data.kpis ? forecast.data : undefined
  const dailySeries = Array.isArray(fc?.daily_series) ? fc.daily_series : []
  const maxDailyTotal = Math.max(0.01, ...(dailySeries.map(d => d.total_usd)))
  const update = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const next = new URLSearchParams()
    if (projectId) next.set('project_id', projectId)
    for (const [key, value] of new FormData(event.currentTarget)) {
      if (typeof value === 'string' && value.trim()) next.set(key, value.trim())
    }
    setFilters(next)
  }
  const goTo = (offset: number) => {
    const next = new URLSearchParams(filters)
    next.set('offset', String(offset))
    setFilters(next)
  }
  const csv = new URLSearchParams(filters)
  csv.set('format', 'csv')
  const page = result?.page
  return <>
    <Heading title={projectId ? 'Project usage' : 'Usage'} description="Review charges, estimates, and production reservations."
      actions={<>{projectId && <Link className="button" to={`/projects/${encodeURIComponent(projectId)}`}>Project</Link>}
        {result && <a className="button" href={`/api/v1/usage?${csv}`} download>Download CSV</a>}</>} />
    {fc && <div className="stack" style={{ marginBottom: 20 }}>
      <Panel title="Spending intelligence & projections" actions={<Field label="Timezone">
        <select value={tz} onChange={e => setTz(e.target.value)} aria-label="Forecast timezone">
          <option value="UTC">UTC</option>
          <option value="America/New_York">America/New_York</option>
          <option value="Europe/London">Europe/London</option>
          <option value="Asia/Kolkata">Asia/Kolkata</option>
        </select>
      </Field>}>
        <div className="panel-body stack">
          {(fc.alerts ?? []).map(a => <div key={a.code} className={`notice ${a.level === 'warning' ? 'attention' : ''}`}>{a.message}</div>)}
          <div className="kpi-strip">
            <div className="kpi-card"><small>Recorded today ({fc.timezone})</small><strong>{usd(fc.kpis.spent_today_usd)}</strong><small>Daily cap {usd(fc.kpis.daily_cap_usd)} ({fc.budget_timezone ?? 'UTC'})</small></div>
            <div className="kpi-card"><small>Calendar week / month</small><strong>{usd(fc.kpis.spent_calendar_week_usd)} / {usd(fc.kpis.spent_calendar_month_usd)}</strong></div>
            <div className="kpi-card"><small>Rolling 7d / 30d</small><strong>{usd(fc.kpis.spent_rolling_7d_usd)} / {usd(fc.kpis.spent_rolling_30d_usd)}</strong></div>
            <div className="kpi-card"><small>Committed reservations</small><strong>{usd(fc.kpis.committed_active_reservations_usd)}</strong><small>Active holds (non-double-counted)</small></div>
            <div className="kpi-card"><small>Cost per successful video</small><strong>{usd(fc.kpis.cost_per_successful_video_usd)}</strong><small>{fc.kpis.completed_videos_count ?? 0} completed</small></div>
            <div className="kpi-card"><small>Shared renders reused</small><strong>{fc.kpis.reused_renders_count ?? 0}</strong><small>Projected 30d: {usd(fc.projections?.projected_rolling_30d_usd)}</small></div>
          </div>
          {fc.quote_evaluation && <p className="muted">
            {fc.quote_evaluation.sample_count > 0
              ? `Quote evaluation across ${fc.quote_evaluation.sample_count} reconciled jobs. ${Math.round((fc.quote_evaluation.coverage ?? 0) * 100)}% inside the estimate range. Mean absolute error ${usd(fc.quote_evaluation.mean_absolute_error_usd)}.`
              : 'The current quote ranges use tariff assumptions. There are no reconciled jobs to compare yet.'}
          </p>}
          {fc.daily_series.length > 0 && <div className="chart-box">
            <strong>Daily spend breakdown (actual vs estimated)</strong>
            <svg role="img" aria-label="Daily spending bar chart" width="100%" height="140" viewBox={`0 0 ${Math.max(320, fc.daily_series.length * 46)} 140`}>
              {fc.daily_series.slice(-14).map((d, idx) => {
                const x = 10 + idx * 44
                const actH = Math.round((d.actual_usd / maxDailyTotal) * 90)
                const estH = Math.round((d.estimated_usd / maxDailyTotal) * 90)
                return <g key={d.date}>
                  <rect x={x} y={108 - actH - estH} width={28} height={Math.max(2, estH)} fill="#94a3b8" rx="3" />
                  <rect x={x} y={108 - actH} width={28} height={Math.max(actH > 0 ? 2 : 0, actH)} fill="#2563eb" rx="3" />
                  <text x={x + 14} y={128} textAnchor="middle" fontSize="9" fill="currentColor">{d.date.slice(5)}</text>
                </g>
              })}
            </svg>
          </div>}
          {((fc.by_stage?.length ?? 0) > 0 || (fc.by_provider?.length ?? 0) > 0) && <div className="form-grid">
            {(fc.by_stage?.length ?? 0) > 0 && <div><strong>Spend by stage</strong><ul>{fc.by_stage.map(s => <li key={s.stage}>{words(s.stage)}: {usd(s.amount_usd, 4)}</li>)}</ul></div>}
            {(fc.by_provider?.length ?? 0) > 0 && <div><strong>Spend by provider</strong><ul>{fc.by_provider.map(p => <li key={p.provider}>{words(p.provider)}: {usd(p.amount_usd, 4)}</li>)}</ul></div>}
          </div>}
        </div>
      </Panel>
      <Panel title="Interactive cost scenario planner">
        <div className="panel-body stack">
          <div className="form-grid">
            <Field label="Videos per day"><input type="number" min={1} max={100} value={simVideosPerDay} onChange={e => setSimVideosPerDay(Number(e.target.value) || 1)} /></Field>
            <Field label="Duration (seconds)"><input type="number" min={10} max={180} value={simDuration} onChange={e => setSimDuration(Number(e.target.value) || 30)} /></Field>
            <Field label="Research model">
              <select value={simStage1Model} onChange={e => setSimStage1Model(e.target.value)}>
                <option value="gpt-5.4-mini">OpenAI gpt-5.4-mini</option>
                <option value="gpt-5.4">OpenAI gpt-5.4</option>
                <option value="claude-sonnet-4-5">Anthropic claude-sonnet-4-5</option>
                <option value="gemini-2.5-flash">Gemini 2.5 Flash</option>
              </select>
            </Field>
            <Field label="Coding model">
              <select value={simStage2Model} onChange={e => setSimStage2Model(e.target.value)}>
                <option value="gpt-6-sol">OpenAI Agents gpt-6-sol</option>
                <option value="claude-sonnet-5-5">Claude Managed claude-sonnet-5-5</option>
              </select>
            </Field>
            <Field label="Expected retry frequency (%)">
              <input type="number" min={0} max={100} value={Math.round(simRetryRate * 100)} onChange={e => setSimRetryRate((Number(e.target.value) || 0) / 100)} />
            </Field>
          </div>
          <div className="within-field">
            {([['instagram_reels', 'Instagram Reels'], ['youtube_shorts', 'YouTube Shorts'], ['youtube_standard', 'YouTube Standard (16:9)']] as const).map(([k, lbl]) => (
              <label key={k} className="check">
                <input type="checkbox" checked={simPlatforms.includes(k)} onChange={e => {
                  setSimPlatforms(prev => e.target.checked ? [...prev, k] : (prev.length > 1 ? prev.filter(x => x !== k) : prev))
                }} />{lbl}
              </label>
            ))}
          </div>
          <div className="actions">
            <button type="button" className="button primary" disabled={scenario.isPending} onClick={() => scenario.mutate()}>
              {scenario.isPending ? 'Calculating scenario…' : 'Simulate monthly & per-video spend'}
            </button>
          </div>
          <ErrorNotice error={scenario.error} />
          {scenario.data && <div className="kpi-strip">
            <div className="kpi-card"><small>Per video (expected)</small><strong>{usd(scenario.data.per_video?.expected_usd)}</strong><small>Low {usd(scenario.data.per_video?.low_usd)} to High {usd(scenario.data.per_video?.conservative_usd)}</small></div>
            <div className="kpi-card"><small>Daily forecast ({scenario.data.videos_per_day}/day)</small><strong>{usd(scenario.data.periods?.daily_expected_usd)}</strong></div>
            <div className="kpi-card"><small>30-day rolling forecast</small><strong>{usd(scenario.data.periods?.rolling_30d_expected_usd)}</strong></div>
            <div className="kpi-card"><small>Shared-source reuse savings</small><strong>{usd(scenario.data.per_video?.reuse_savings_usd)} / video</strong></div>
          </div>}
        </div>
      </Panel>
    </div>}
    <form key={query} className="panel-body stack" onSubmit={update}>
      <div className="form-grid">
        <Field label="Search usage"><input name="q" type="search" maxLength={120} defaultValue={filters.get('q') ?? ''} /></Field>
        <Field label="From date (UTC)"><input name="from_date" type="date" defaultValue={filters.get('from_date') ?? ''} /></Field>
        <Field label="Before date (UTC)"><input name="before_date" type="date" defaultValue={filters.get('before_date') ?? ''} /></Field>
        <Field label="Provider"><input name="provider" maxLength={50} defaultValue={filters.get('provider') ?? ''} /></Field>
        <Field label="Model"><input name="model" maxLength={200} defaultValue={filters.get('model') ?? ''} /></Field>
        <Field label="Stage"><input name="stage" maxLength={30} defaultValue={filters.get('stage') ?? ''} /></Field>
        <Field label="Attempt outcome"><select name="outcome" defaultValue={filters.get('outcome') ?? ''}>
          <option value="">All outcomes</option><option value="completed">Completed</option>
          <option value="failed">Failed</option><option value="pending">Pending</option>
        </select></Field>
        <Field label="Cost basis"><select name="basis" defaultValue={filters.get('basis') ?? ''}>
          <option value="">All bases</option>
          {Object.entries({ ...basisLabels, unavailable: 'Unavailable' }).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select></Field>
        <Field label="Group by"><select name="group_by" defaultValue={filters.get('group_by') ?? 'stage'}>
          <option value="stage">Stage</option><option value="provider">Provider</option><option value="model">Model</option>
          <option value="day">Day (UTC)</option><option value="outcome">Attempt outcome</option><option value="job_status">Current job status</option>
        </select></Field>
        <Field label="Sort"><select name="sort" defaultValue={filters.get('sort') ?? 'newest'}>
          <option value="newest">Newest</option><option value="oldest">Oldest</option><option value="highest_cost">Highest cost</option>
        </select></Field>
      </div>
      <div className="actions"><button className="button primary">Apply filters</button>
        <Link className="button" to={projectId ? `/usage?project_id=${encodeURIComponent(projectId)}` : '/usage'}>Reset</Link>
      </div>
    </form>
    {usage.isPending && <Loading />}
    <ErrorNotice error={usage.error} />
    {result && <div className="stack">
      <div className="metric-strip">
        {Object.entries(basisLabels).map(([basis, label]) => <div className="metric" key={basis}>
          <div>{label}</div><strong>{amount(result.summary ? result.summary.by_basis[basis]?.amount : recordedCost(result.records, basis))}</strong>
        </div>)}
        {result.summary && <div className="metric"><div>Records without a price</div><strong>{result.summary.by_basis.unavailable?.records ?? 0}</strong></div>}
      </div>
      {result.settlement && <Panel title="Cost settlement & reconciliation">
        <div className="panel-body">
          <dl className="detail-grid">
            <div><dt>Settlement state</dt><dd>{words(result.settlement.settlement_state)}</dd></div>
            <div><dt>Pending operations</dt><dd>{result.settlement.pending_operations_count} ({amount(result.settlement.pending_estimated_usd)} est.)</dd></div>
            <div><dt>Failed chargeable records</dt><dd>{result.settlement.failed_records_count} ({amount(result.settlement.failed_chargeable_usd)})</dd></div>
            <div><dt>Completed videos</dt><dd>{result.settlement.completed_videos_count}</dd></div>
            <div><dt>Cost per completed video</dt><dd>{result.settlement.cost_per_completed_video_usd !== null ? amount(result.settlement.cost_per_completed_video_usd) : `Unavailable (${words(result.settlement.cost_per_video_status)})`}</dd></div>
          </dl>
        </div>
      </Panel>}
      {result.reservation && <Panel title={projectId ? 'Project reservations' : 'Workspace reservations'}>
        <div className="panel-body">
          {result.reservation.project_limit_cents !== null && <p>Project limit {amount(result.reservation.project_limit_cents / 100)}</p>}
          <p>Authorized job budgets {amount(result.reservation.authorized_usd)}</p>
          <p>Open or recoverable job budgets {amount(result.reservation.open_or_recoverable_usd)}</p>
        </div>
      </Panel>}
      {result.summary?.groups.length ? <Panel title={`Usage by ${words(result.summary.group_by).toLowerCase()}`}>
        <div className="table-scroll"><table>
          <thead><tr><th scope="col">Group</th><th scope="col">Reported</th><th scope="col">Observed</th><th scope="col">Estimated</th><th scope="col">Unpriced records</th></tr></thead>
          <tbody>{result.summary.groups.map(group => <tr key={group.key ?? 'unassigned'}>
            <th scope="row">{group.key ?? 'Unassigned'}</th>
            {Object.keys(basisLabels).map(basis => <td key={basis}>{amount(group.by_basis[basis]?.amount)}</td>)}
            <td>{group.by_basis.unavailable?.records ?? 0}</td>
          </tr>)}</tbody>
        </table></div>
        {result.summary.groups_truncated && <p className="panel-body">Some groups are hidden. Apply filters to narrow the result.</p>}
      </Panel> : null}
      <Panel title="Usage records">
        {result.records.length ? <div className="table-scroll"><table>
          <thead><tr><th scope="col">Provider</th><th scope="col">Stage</th><th scope="col">Amount</th><th scope="col">Time</th><th scope="col">Recorded</th></tr></thead>
          <tbody>{result.records.map((entry, index) => <tr key={entry.id ?? index}>
            <th scope="row">{entry.provider ? words(entry.provider) : 'Unknown'}
              {entry.job_id && <small><Link to={`/jobs/${encodeURIComponent(entry.job_id)}`}>{entry.topic || 'Open job'}</Link></small>}
              {entry.project_id && <small><Link to={`/usage?project_id=${encodeURIComponent(entry.project_id)}`}>{entry.project_name || 'Project usage'}</Link></small>}
            </th>
            <td>{words(entry.stage ?? 'Unavailable')}{entry.model && <small>{entry.model}</small>}
              {typeof entry.metrics?.outcome === 'string' && <small>{words(entry.metrics.outcome)}</small>}
            </td>
            <td>{amount(entry.amount)} {entry.basis && <small>{words(entry.basis)}</small>}</td>
            <td>{typeof entry.metrics?.audio_seconds === 'number'
              ? `${entry.metrics.audio_seconds} s audio (${entry.metrics.characters ?? 0} chars)`
              : typeof entry.metrics?.elapsed_seconds === 'number' ? `${entry.metrics.elapsed_seconds} s`
                : typeof entry.metrics?.seconds === 'number' ? `${entry.metrics.seconds} s` : '—'}</td>
            <td>{dateTime(entry.created_at)}</td>
          </tr>)}</tbody>
        </table></div> : <Empty title="No itemized usage records" />}
        {page && page.total > page.limit && <div className="panel-body actions">
          <button className="button" disabled={!page.offset} onClick={() => goTo(Math.max(0, page.offset - page.limit))}>Previous</button>
          <span>{page.offset + 1} to {Math.min(page.offset + page.limit, page.total)} of {page.total}</span>
          <button className="button" disabled={page.offset + page.limit >= page.total} onClick={() => goTo(page.offset + page.limit)}>Next</button>
        </div>}
      </Panel>
    </div>}
  </>
}
