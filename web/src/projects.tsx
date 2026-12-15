import { Plus } from 'lucide-react'
import { useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { request } from './api'
import type { CreativeProject, Job, SpeakerCastEntry, VoiceConfiguration } from './api'
import { DirectVideoGeneratorPanel, HybridEditorPanel } from './editor'
import { ProjectReferences } from './references'
import { styleLabels } from './style-previews'
import { Empty, ErrorNotice, Field, fieldText, Heading, JobTable, Loading, Panel, useAction, useIntentKey, useResource, words } from './ui'
import { VoiceBrowserPanel } from './voice-browser'

const pageSize = 30
const dollars = new Intl.NumberFormat(undefined, { style: 'currency', currency: 'USD' })

function Pages({ offset, count, change }: { offset: number; count: number; change: (offset: number) => void }) {
  if (!offset && count < pageSize) return null
  return <div className="panel-body actions">
    <button className="button" type="button" disabled={!offset} onClick={() => change(offset - pageSize)}>Previous</button>
    <button className="button" type="button" disabled={count < pageSize} onClick={() => change(offset + pageSize)}>Next</button>
  </div>
}

export function ProjectsPage({ canProduce }: { canProduce: boolean }) {
  const [creating, setCreating] = useState(false)
  const [offset, setOffset] = useState(0)
  const navigate = useNavigate()
  const projects = useResource<CreativeProject[]>(`/projects?limit=${pageSize}&offset=${offset}`)
  const keyFor = useIntentKey()
  const create = useAction((body: Partial<CreativeProject>) => request<CreativeProject>('/projects', {
    method: 'POST', body, idempotencyKey: keyFor(body),
  }), project => navigate(`/projects/${encodeURIComponent(project.id)}`))
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const budget = fieldText(form, 'budget')
    create.mutate({
      name: fieldText(form, 'name'), brief: fieldText(form, 'brief'), audience: fieldText(form, 'audience'),
      language: fieldText(form, 'language'), style_id: fieldText(form, 'style_id'),
      budget_cents: budget ? Math.round(Number(budget) * 100) : null,
    })
  }
  return <>
    <Heading title="Projects" actions={canProduce && !creating &&
      <button className="button primary" type="button" onClick={() => setCreating(true)}><Plus size={17} aria-hidden />New project</button>
    } />
    {creating && <Panel title="New project">
      <form className="panel-body stack" onSubmit={submit}>
        <div className="form-grid">
          <Field label="Project name"><input name="name" required maxLength={160} /></Field>
          <Field label="Audience"><input name="audience" maxLength={240} defaultValue="General audience" /></Field>
          <Field label="Default language"><input name="language" required maxLength={30} defaultValue="en" /></Field>
          <Field label="Default style"><select name="style_id">
            {Object.entries(styleLabels).map(([id, label]) => <option key={id} value={id}>{label}</option>)}
          </select></Field>
          <Field label="Project budget (USD)" hint="Optional limit on the total budgets reserved by new video jobs.">
            <input name="budget" type="number" min={0.01} max={10000} step={0.01} />
          </Field>
        </div>
        <Field label="Creative brief"><textarea name="brief" rows={4} maxLength={5000} /></Field>
        <ErrorNotice error={create.error} />
        <div className="actions">
          <button className="button" type="button" disabled={create.isPending} onClick={() => { create.reset(); setCreating(false) }}>Cancel</button>
          <button className="button primary" disabled={create.isPending}>{create.isPending ? 'Creating…' : 'Create project'}</button>
        </div>
      </form>
    </Panel>}
    {projects.isPending && <Loading />}
    <ErrorNotice error={projects.error} />
    {projects.data && <Panel title="Workspace projects">
      {projects.data.length ? <div className="panel-body stack">{projects.data.map(project => (
        <article className="list-row" key={project.id}>
          <Link to={`/projects/${encodeURIComponent(project.id)}`}>{project.name}</Link>
          <span>{styleLabels[project.style_id as keyof typeof styleLabels]}</span>
        </article>
      ))}</div> : <Empty title={offset ? 'No more projects' : 'No projects yet'} />}
      <Pages offset={offset} count={projects.data.length} change={setOffset} />
    </Panel>}
  </>
}

export function ProjectPage({ canProduce, canViewUsage }: { canProduce: boolean; canViewUsage: boolean }) {
  const { id = '' } = useParams()
  return <ProjectDetail key={id} id={id} canProduce={canProduce} canViewUsage={canViewUsage} />
}

function ProjectDetail({ id, canProduce, canViewUsage }: { id: string; canProduce: boolean; canViewUsage: boolean }) {
  const [view] = useSearchParams()
  const [offset, setOffset] = useState(0)
  const [voiceConfig, setVoiceConfig] = useState<VoiceConfiguration | null | undefined>(undefined)
  const [speakerCast, setSpeakerCast] = useState<Record<string, SpeakerCastEntry> | undefined>(undefined)
  const project = useResource<CreativeProject>(`/projects/${encodeURIComponent(id)}`)
  const jobs = useResource<Job[]>(`/videos?project_id=${encodeURIComponent(id)}&limit=${pageSize}&offset=${offset}`, {
    enabled: project.isSuccess, poll: 5000,
  })
  const saveVoiceDefaults = useAction((payload: { voice_config: VoiceConfiguration | null; speaker_cast: Record<string, SpeakerCastEntry> | null }) => {
    const v = project.data
    if (!v) return Promise.resolve(null)
    return request(`/projects/${encodeURIComponent(v.id)}`, {
      method: 'PATCH',
      body: {
        schema_version: '1.0.0',
        name: v.name,
        brief: v.brief,
        audience: v.audience,
        language: v.language,
        style_id: v.style_id,
        output_formats: v.output_formats,
        budget_cents: v.budget_cents,
        voice_config: payload.voice_config,
        speaker_cast: payload.speaker_cast,
      },
    })
  })
  if (project.isPending) return <Loading />
  if (!project.data) return <ErrorNotice error={project.error} />
  const value = project.data
  const activeVoiceConfig = voiceConfig === undefined ? (value.voice_config ?? null) : voiceConfig
  const activeSpeakerCast = speakerCast === undefined ? (value.speaker_cast ?? {}) : speakerCast
  return <>
    <Heading title={value.name} actions={canProduce &&
      <Link className="button primary" to={`/create?project=${encodeURIComponent(value.id)}`}>
        <Plus size={17} aria-hidden />Create video
      </Link>} />
    <nav className="project-views actions" aria-label="Project workspace">
      <Link className="button" to={`/projects/${encodeURIComponent(value.id)}`} aria-current={view.get('view') !== 'editor' ? 'page' : undefined}>Overview</Link>
      <Link className="button" to={`/projects/${encodeURIComponent(value.id)}?view=editor`} aria-current={view.get('view') === 'editor' ? 'page' : undefined}>Editor</Link>
      <Link className="button" to={`/projects/${encodeURIComponent(value.id)}#project-references`}>References</Link>
      <Link className="button" to={`/projects/${encodeURIComponent(value.id)}#project-videos`}>Videos</Link>
    </nav>
    {jobs.data?.some(job => job.stage2_model === 'demo-fixture') && <p className="notice attention project-demo">Demo / seeded local artifact</p>}
    {view.get('view') === 'editor' ? <HybridEditorPanel projectId={value.id} canProduce={canProduce} /> : <div className="stack">
    <Panel title="Creative direction">
      <div className="panel-body stack">
        {value.brief && <p>{value.brief}</p>}
        <dl>
          <dt>Audience</dt><dd>{value.audience}</dd>
          <dt>Language</dt><dd>{value.language}</dd>
          <dt>Style</dt><dd>{styleLabels[value.style_id as keyof typeof styleLabels]}</dd>
          <dt>Output format</dt><dd>{value.output_formats.join(', ')}</dd>
          {value.voice_config && <>
            <dt>Default narrator</dt>
            <dd>{value.voice_config.voice_id} ({words(value.voice_config.provider_id)}{value.voice_config.model_id ? ` · ${value.voice_config.model_id}` : ''})</dd>
          </>}
          {value.budget_cents !== null && <><dt>Project reservation limit</dt><dd>{dollars.format(value.budget_cents / 100)}</dd></>}
        </dl>
        {canProduce && <div className="stack">
          <VoiceBrowserPanel
            value={activeVoiceConfig}
            speakerCast={activeSpeakerCast}
            language={value.language}
            onChange={setVoiceConfig}
            onSpeakerCastChange={setSpeakerCast}
          />
          <ErrorNotice error={saveVoiceDefaults.error} />
          <div className="actions">
            <button
              type="button"
              className="button compact"
              disabled={saveVoiceDefaults.isPending}
              onClick={() => saveVoiceDefaults.mutate({
                voice_config: activeVoiceConfig,
                speaker_cast: Object.keys(activeSpeakerCast).length > 0 ? activeSpeakerCast : null,
              })}
            >
              Save project audio defaults
            </button>
            {saveVoiceDefaults.isSuccess && <small>Project audio defaults saved.</small>}
          </div>
        </div>}
      </div>
    </Panel>
    {canViewUsage && <div className="actions">
      <Link className="button" to={`/usage?project_id=${encodeURIComponent(value.id)}`}>View project usage</Link>
    </div>}
    <div id="project-references"><ProjectReferences id={value.id} canProduce={canProduce} /></div>
    <DirectVideoGeneratorPanel projectId={value.id} canProduce={canProduce} />
    <HybridEditorPanel projectId={value.id} canProduce={canProduce} />
    <div id="project-videos"><Panel title="Project videos">
      {jobs.isPending && <Loading />}
      <ErrorNotice error={jobs.error} />
      {jobs.data && <><JobTable jobs={jobs.data} /><Pages offset={offset} count={jobs.data.length} change={setOffset} /></>}
    </Panel></div>
    </div>}
  </>
}
