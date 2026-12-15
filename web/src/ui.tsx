import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertCircle, Film, LoaderCircle } from 'lucide-react'
import { cloneElement, isValidElement, useId, useRef } from 'react'
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { createIdempotencyKey, errorMessage, request } from './api'
import type { Identity, Job, UsageRecord } from './api'

const activeStates = ['queued', 'discovering', 'researching', 'scripting', 'spec_validation', 'generating', 'rendering', 'qa', 'revision_requested', 'cancellation_requested']
export const isActive = (state: string) => activeStates.includes(state)
export const isBlocked = (state: string) => ['failed', 'blocked', 'blocked_external', 'rejected'].includes(state.toLowerCase())
export const words = (value: string) => value.replace(/_/g, ' ').replace(/^./, letter => letter.toUpperCase())
export const dateTime = (value?: string | null) => value && !Number.isNaN(Date.parse(value))
  ? new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value)) : '—'
export const amount = (value: unknown) => typeof value === 'number'
  ? new Intl.NumberFormat(undefined, { style: 'currency', currency: 'USD', maximumFractionDigits: 4 }).format(value) : 'Unavailable'
export function recordedCost(records: UsageRecord[] | undefined, basis: string, since?: Date) {
  const values = records?.filter(record => record.basis === basis && (!since || (record.created_at && Date.parse(record.created_at) >= since.getTime())))
    .flatMap(record => typeof record.amount === 'number' ? [record.amount] : [])
  return values?.length ? values.reduce((sum, value) => sum + value, 0) : undefined
}
export const can = (user: Identity, ...roles: string[]) =>
  user.roles.some(role => ['owner', 'admin', ...roles].includes(role.toLowerCase()))

export function useResource<T>(path: string, options: { enabled?: boolean; poll?: number } = {}) {
  return useQuery({
    queryKey: ['studio', path],
    queryFn: ({ signal }) => request<T>(path, { signal }),
    enabled: options.enabled ?? true, refetchInterval: options.poll, retry: false,
  })
}

export function useAction<T, V>(
  action: (value: V) => Promise<T>, onSuccess?: (value: T) => void,
  feedback?: { pending: string; success: string },
) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: action,
    meta: feedback ? { actionFeedback: feedback } : undefined,
    onSuccess: value => {
      void client.invalidateQueries({ queryKey: ['studio'] })
      onSuccess?.(value)
    },
  })
}

export function useIntentKey() {
  const keys = useRef(new Map<string, string>())
  return (payload: unknown) => {
    const identity = JSON.stringify(payload)
    let key = keys.current.get(identity)
    if (!key) {
      key = createIdempotencyKey()
      keys.current.set(identity, key)
    }
    return key
  }
}

export function Heading({ title, description, actions }: { title: string; description?: string; actions?: ReactNode }) {
  return <header className="page-heading"><div><h1>{title}</h1>{description && <p>{description}</p>}</div>{actions && <div className="actions">{actions}</div>}</header>
}

export function Panel({ title, children, actions, className = '' }: { title: string; children: ReactNode; actions?: ReactNode; className?: string }) {
  return <section className={`panel ${className}`} aria-label={title}>
    <header className="panel-heading"><h2>{title}</h2>{actions}</header>
    {children}
  </section>
}
export function Status({ value }: { value: string }) {
  const status = value.toLowerCase()
  let tone = 'neutral'
  if (['ready', 'published', 'approved', 'pass', 'enabled', 'online', 'connected', 'completed'].includes(status)) tone = 'good'
  if (isActive(status) || status === 'running') tone = 'working'
  if (['awaiting_review', 'awaiting_plan_review', 'scheduled', 'permission_required', 'needs_review', 'paused'].includes(status)) tone = 'attention'
  if (isBlocked(status) || status === 'temporarily_failed') tone = 'danger'
  return <span className={`status ${tone}`}><span aria-hidden="true" />{words(status)}</span>
}
export function ErrorNotice({ error }: { error: unknown }) {
  return error ? <div className="notice danger" role="alert"><AlertCircle size={17} aria-hidden />{errorMessage(error)}</div> : null
}
export function Loading() {
  return <div className="empty" role="status"><LoaderCircle className="spinner" size={22} aria-hidden />Loading studio data…</div>
}
export function Empty({ title, description, action }: { title: string; description?: string; action?: ReactNode }) {
  return <div className="empty"><div className="empty-icon"><Film size={21} aria-hidden /></div><strong>{title}</strong>{description && <p>{description}</p>}{action}</div>
}
export function JobTable({ jobs, empty = 'No videos to show' }: { jobs: Job[]; empty?: string }) {
  if (jobs.length === 0) return <Empty title={empty} />
  return <div className="table-scroll"><table>
    <thead><tr><th scope="col">Video</th><th scope="col">Status</th><th scope="col">Production</th><th scope="col">Updated</th></tr></thead>
    <tbody>{jobs.map(job => <tr key={job.id}>
      <th scope="row"><Link to={`/jobs/${encodeURIComponent(job.id)}`}>{job.title || job.topic || 'Untitled video'}</Link><small>{words(job.entry_mode)}</small></th>
      <td><Status value={job.status} /></td>
      <td>{job.stage2_provider ? words(job.stage2_provider) : 'Unresolved'}</td>
      <td>{dateTime(job.updated_at)}</td>
    </tr>)}</tbody>
  </table></div>
}
export function DataDetails({ title, value }: { title: string; value: unknown }) {
  if (value == null) return null
  return <details className="data-details"><summary>{title}</summary><pre>{JSON.stringify(value, null, 2)}</pre></details>
}
export function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  const labelId = useId()
  const hintId = `${labelId}-hint`
  const control = isValidElement<{ 'aria-labelledby'?: string; 'aria-describedby'?: string }>(children)
    && typeof children.type === 'string' && ['input', 'textarea', 'select'].includes(children.type)
    ? cloneElement(children, {
      'aria-labelledby': children.props['aria-labelledby'] ?? labelId,
      'aria-describedby': [children.props['aria-describedby'], hint && hintId].filter(Boolean).join(' ') || undefined,
    })
    : children
  return <label className="field"><span id={labelId}>{label}</span>{control}{hint && <small id={hintId}>{hint}</small>}</label>
}
export function fieldText(form: FormData, key: string) {
  return String(form.get(key) ?? '').trim()
}
export function fieldNumber(form: FormData, key: string) {
  return Number(form.get(key))
}
