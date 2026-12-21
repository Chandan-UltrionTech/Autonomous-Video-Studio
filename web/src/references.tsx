import type { FormEvent } from 'react'
import { useId, useState } from 'react'
import { createPortal } from 'react-dom'
import { useQueryClient } from '@tanstack/react-query'
import { request, safeMedia } from './api'
import type { ReferenceAsset } from './api'
import { PaidIntelligenceDialog } from './features/intelligence/PaidIntelligenceDialog'
import { queryKeys } from './lib/query-keys'
import { Empty, ErrorNotice, Field, fieldText, Loading, Panel, useAction, useResource } from './ui'

const roles: Record<string, string> = {
  visual: 'Visual inspiration', character: 'Character', environment: 'Environment',
  brand: 'Brand or color', composition: 'Composition', source: 'Authorized source',
  motion: 'Motion', rhythm: 'Editing rhythm', atmosphere: 'Atmosphere',
}

const accepts = { image: 'image/png,image/jpeg,image/webp', video: 'video/mp4', audio: 'audio/wav,audio/mpeg,.wav,.mp3' }
type ReferenceKind = keyof typeof accepts

function ReferenceInterpretation({ asset, embedded, onSave }: { asset: ReferenceAsset; embedded?: boolean; onSave?: () => void }) {
  const id = useId()
  const speech = useAction(() => request<{ transcript: string; words_per_minute: number; segment_pauses: number }>(
    asset.url.replace(/^\/api\/v1/, '') + '/speech-draft', { method: 'POST' }))
  const [note, setNote] = useState(asset.interpretation?.note ?? '')
  const [decision, setDecision] = useState(asset.interpretation?.decision ?? 'accepted')
  const save = useAction((body: { expected_revision: number; note: string; decision: string }) =>
    request(`${asset.url.replace(/^\/api\/v1/, '')}/interpretations`, { method: 'POST', body }), onSave,
  { pending: 'Saving reference guidance…', success: 'Reference guidance saved.' })
  const autoAnalyze = useAction(() =>
    request(`${asset.url.replace(/^\/api\/v1/, '')}/interpretations/auto`, { method: 'POST' }), onSave)
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    event.stopPropagation()
    if (!save.isPending) save.mutate({ expected_revision: asset.interpretation?.revision ?? 0, note, decision })
  }
  const fields = <div className="stack">
    <Field label="Creative interpretation" hint="Describe what to use and what to avoid.">
      <textarea form={id} name="note" rows={3} maxLength={1600} value={note} onChange={event => setNote(event.target.value)} />
    </Field>
    <Field label="Interpretation decision"><select form={id} name="decision" value={decision}
      onChange={event => setDecision(event.target.value as typeof decision)}>
      <option value="accepted">Accept for future production</option><option value="rejected">Exclude this interpretation</option>
    </select></Field>
    <div><button form={id} type="submit" className="button" disabled={save.isPending || autoAnalyze.isPending}>
      {save.isPending ? 'Saving…' : 'Save interpretation'}
    </button></div>
    <ErrorNotice error={save.error} />
  </div>
  return <details>
    <summary>Reference guidance</summary>
    {asset.mime === 'audio/wav' && <>
      <button type="button" className="button compact" disabled={speech.isPending} onClick={() => speech.mutate()}>
        {speech.isPending ? 'Transcribing locally…' : 'Transcribe locally'}
      </button>
      <ErrorNotice error={speech.error} />
      {speech.data && <div>
        <p>{speech.data.transcript}</p>
        <p>Estimated {speech.data.words_per_minute} words per minute · {speech.data.segment_pauses} gaps between segments of at least half a second</p>
        <button type="button" className="button compact" onClick={() => {
          const draft = speech.data
          if (draft) setNote(current => [current, 'Speech draft (' + draft.words_per_minute + ' wpm) — ' + draft.transcript].filter(Boolean).join('\n').slice(0, 1600))
        }}>Append to guidance for review</button>
      </div>}
    </>}
    <div className="actions" style={{ marginBottom: '0.5rem' }}>
      <button type="button" className="button compact" disabled={autoAnalyze.isPending || save.isPending} onClick={() => autoAnalyze.mutate()}>
        {autoAnalyze.isPending ? 'Analyzing…' : 'Generate a note from measured observations'}
      </button>
    </div>
    <ErrorNotice error={autoAnalyze.error} />
    {embedded ? <>{createPortal(<form id={id} onSubmit={submit} />, document.body)}{fields}</>
      : <form id={id} onSubmit={submit}>{fields}</form>}
  </details>
}

function ReferencePreview({ asset }: { asset: Pick<ReferenceAsset, 'url' | 'mime' | 'label'> }) {
  const src = safeMedia(asset.url)
  if (!src) return null
  if (asset.mime === 'video/mp4') return <video src={src} controls preload="metadata" playsInline aria-label={asset.label} />
  if (asset.mime === 'audio/wav') return <audio src={src} controls preload="metadata" aria-label={asset.label} />
  return <img src={src} alt={asset.label} loading="lazy" decoding="async" />
}

export function ReferencePicker({ id, selected, onSelection, initialVision, onVisionChange }: {
  id: string; selected: string[]; onSelection: (ids: string[]) => void
  initialVision?: boolean; onVisionChange: () => void
}) {
  const references = useResource<{ assets: ReferenceAsset[]; upload_ready: boolean }>(`/projects/${encodeURIComponent(id)}/media`)
  const assets = references.data?.assets ?? []
  const toggle = (assetId: string, checked: boolean) => onSelection(checked ? [...selected, assetId] : selected.filter(value => value !== assetId))
  return <Panel title="References">
    <p className="panel-body reference-intro">The coding agent receives observations and accepted guidance. Direct generation checks media rights separately.</p>
    {references.isPending && <Loading />}
    <ErrorNotice error={references.error} />
    {references.data && (assets.length ? <div className="panel-body stack">
      <p>{selected.length} of 8 references selected</p>
      <label className="check"><input type="checkbox" name="reference_vision" defaultChecked={initialVision}
        onChange={onVisionChange} />Allow the creative model to analyze eligible still images</label>
      <small>OpenAI GPT-5.4 mini can receive up to four normalized stills for analysis. Other combinations use text observations.</small>
      {assets.map(asset => <article className="reference-row" key={asset.id}>
        <ReferencePreview asset={asset} />
        <div>
          <label className="check"><input type="checkbox" checked={selected.includes(asset.id)}
            disabled={selected.length >= 8 && !selected.includes(asset.id)}
            onChange={event => toggle(asset.id, event.target.checked)} />Use {asset.label}</label>
          <small>{roles[asset.role] ?? asset.role} / {asset.rights === 'authorized_reuse' ? 'Reuse authorized' : 'Inspiration only'}</small>
          {asset.interpretation?.decision === 'accepted' && <p>{asset.interpretation.note}</p>}
          <ReferenceInterpretation key={asset.interpretation?.revision ?? 0} asset={asset} embedded onSave={onVisionChange} />
        </div>
      </article>)}
    </div> : <Empty title="No project references available" />)}
    {references.data && (references.data.upload_ready
      ? <ReferenceUpload id={id} embedded onUploaded={asset => {
        if (selected.length < 8 && !selected.includes(asset.id)) toggle(asset.id, true)
      }} />
      : <p className="panel-body notice attention">Uploads are unavailable until the isolated media inspector is running. You can still select saved references.</p>)}
  </Panel>
}

type MediaList = { assets: ReferenceAsset[]; upload_ready: boolean }

// Embedded controls use a separate form owner so upload and production retain native validation.
export function ReferenceUpload({ id, embedded = false, onUploaded }: {
  id: string; embedded?: boolean; onUploaded?: (asset: ReferenceAsset) => void
}) {
  const formId = useId()
  const [kind, setKind] = useState<ReferenceKind>('image')
  const [dropped, setDropped] = useState<File | null>(null)
  const [invalid, setInvalid] = useState('')
  const [label, setLabel] = useState('')
  const [fileKey, setFileKey] = useState(0)
  const client = useQueryClient()
  const path = `/projects/${encodeURIComponent(id)}/media`
  const upload = useAction(({ file, params, title }: { file: File; params: URLSearchParams; title: string }) =>
    request<ReferenceAsset>(`${path}?${params}`, { method: 'POST', body: file, referenceLabel: title }), asset => {
    client.setQueryData<MediaList>(['studio', path], current => current && ({
      ...current, assets: [asset, ...current.assets.filter(item => item.id !== asset.id)],
    }))
    onUploaded?.(asset)
    setDropped(null)
    setLabel('')
    setFileKey(value => value + 1)
  }, { pending: 'Uploading and checking reference…', success: 'Reference saved to the project.' })
  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    event.stopPropagation()
    const fields = new FormData(event.currentTarget)
    const file = dropped ?? fields.get('reference')
    setInvalid('')
    if (!(file instanceof File) || !file.size) return setInvalid('Choose a reference file to upload.')
    if (file.size > 8 * 1024 * 1024) return setInvalid('This file exceeds the 8 MiB limit. Export a smaller copy and try again.')
    if (!accepts[kind].split(',').some(type => type === file.type || (type.startsWith('.') && file.name.toLowerCase().endsWith(type)))) {
      return setInvalid('Choose a supported file for the selected reference type.')
    }
    const role = fieldText(fields, 'role')
    const rights = fieldText(fields, 'rights')
    if (role === 'source' && rights !== 'authorized_reuse') return setInvalid('Confirm reuse permission to upload this as source material.')
    upload.mutate({ file, params: new URLSearchParams({ role, rights, kind }), title: label.trim() || file.name.slice(0, 160) })
  }
  const controls = <>
    <div className="form-grid">
      <Field label="Reference type"><select form={formId} value={kind} onChange={event => {
        setKind(event.target.value as ReferenceKind); setDropped(null); setInvalid('')
      }} disabled={upload.isPending}>
        <option value="image">Still image</option><option value="video">Video clip</option><option value="audio">Audio clip</option>
      </select></Field>
      <div className="reference-drop" onDragOver={event => event.preventDefault()} onDrop={event => {
        event.preventDefault()
        if (upload.isPending || !event.dataTransfer.files.length) return
        if (event.dataTransfer.files.length > 1) return setInvalid('Upload one reference at a time.')
        setDropped(event.dataTransfer.files[0]); setInvalid('')
      }}>
        <Field label="Reference file" hint={kind === 'image' ? 'Drop or choose PNG, JPEG, or WebP up to 8 MiB.'
          : `Drop or choose ${kind === 'video' ? 'H.264 MP4' : 'WAV or MP3'} up to 8 MiB and 30 seconds.`}>
          <input key={`${kind}-${fileKey}`} form={formId} type="file" name="reference" accept={accepts[kind]}
            disabled={upload.isPending} onChange={() => { setDropped(null); setInvalid('') }} />
        </Field>
        {dropped && <small>Selected: {dropped.name}</small>}
      </div>
      <Field label="Label" hint="Optional. Defaults to the filename."><input form={formId} name="label" maxLength={160}
        value={label} disabled={upload.isPending} onChange={event => setLabel(event.target.value)} /></Field>
      <Field label="Reference role"><select form={formId} name="role" disabled={upload.isPending}>
        {Object.entries(roles).map(([value, title]) => <option key={value} value={value}>{title}</option>)}
      </select></Field>
      <Field label="Usage permission"><select form={formId} name="rights" disabled={upload.isPending}>
        <option value="inspiration_only">Inspiration only</option>
        <option value="authorized_reuse">I have permission to reuse this media</option>
      </select></Field>
    </div>
    {invalid && <p className="notice danger" role="alert">{invalid}</p>}
    <ErrorNotice error={upload.error} />
    {upload.isSuccess && <p role="status">{upload.data.label} was saved to the project.</p>}
    <div className="actions"><button className="button" type="submit" form={formId} disabled={upload.isPending}>
      {upload.isPending ? 'Uploading and checking media…' : 'Upload reference'}
    </button></div>
  </>
  return embedded ? <div className="panel-body stack reference-upload">
    {createPortal(<form id={formId} onSubmit={submit} />, document.body)}
    {controls}
  </div> : <form id={formId} className="panel-body stack reference-upload" onSubmit={submit}>{controls}</form>
}

type CatalogItem = {
  catalog_id: string; external_id: string; title: string; source_url: string; download_url: string;
  license: string; attribution: string;
}

function CatalogSearch({ projectId }: { projectId: string }) {
  const [catalog, setCatalog] = useState('wikimedia_commons')
  const [query, setQuery] = useState('')
  const [imported, setImported] = useState('')
  const client = useQueryClient()
  const base = '/projects/' + encodeURIComponent(projectId) + '/media/catalog'
  const search = useAction(() => request<{ items: CatalogItem[] }>(base + '/search', {
    method: 'POST', body: { catalog_id: catalog, query: query.trim() },
  }))
  const acquire = useAction(({ catalog_id, external_id, title, source_url, download_url, license, attribution }: CatalogItem) =>
    request<ReferenceAsset>(base + '/acquire', {
      method: 'POST', body: { catalog_id, external_id, label: title.slice(0, 160), source_url, download_url, license, attribution },
    }), asset => {
    setImported(asset.label)
    void client.invalidateQueries({ queryKey: queryKeys.projectMedia(projectId) })
    void client.invalidateQueries({ queryKey: queryKeys.project(projectId) })
  })
  return <details className="panel-body stack">
    <summary>Find licensed images</summary>
    <form className="stack" onSubmit={event => {
      event.preventDefault()
      if (query.trim()) search.mutate()
    }}>
      <Field label="Image catalog"><select value={catalog} onChange={event => setCatalog(event.target.value)}>
        <option value="wikimedia_commons">Wikimedia Commons</option>
        <option value="openverse">Openverse</option>
      </select></Field>
      <Field label="Search licensed images"><input required maxLength={200} value={query}
        onChange={event => setQuery(event.target.value)} /></Field>
      <button className="button" disabled={search.isPending}>Search images</button>
    </form>
    <ErrorNotice error={search.error} />
    <ErrorNotice error={acquire.error} />
    {imported ? <p role="status">Added {imported} to project references.</p> : null}
    {search.data?.items.length === 0 ? <p>No eligible images found.</p> : null}
    <ul className="stack">
      {search.data?.items.map(item => <li key={item.catalog_id + item.external_id} className="stack">
        <strong>{item.title}</strong>
        <small>{item.license}{item.attribution ? ' · ' + item.attribution : ''}</small>
        <a href={item.source_url} target="_blank" rel="noopener noreferrer">View source</a>
        <button type="button" className="button compact" disabled={acquire.isPending}
          onClick={() => acquire.mutate(item)}>Add image to project</button>
      </li>)}
    </ul>
  </details>
}

type SavedVersion = { id: string; name: string; number: number; family_id: string }
type LibraryAsset = Pick<ReferenceAsset, 'id' | 'label' | 'role' | 'mime' | 'url'> & {
  project_name: string; project_id: string; license: string | null; sha256: string;
  version?: SavedVersion | null;
}

function WorkspaceReferenceLibrary({ projectId }: { projectId: string }) {
  const client = useQueryClient()
  const [search, setSearch] = useState('')
  const [selected, setSelected] = useState<LibraryAsset | null>(null)
  const [added, setAdded] = useState('')
  const base = '/production-library/assets'
  const [parent, setParent] = useState<LibraryAsset | null>(null)
  const [name, setName] = useState('')
  const [pinning, setPinning] = useState<LibraryAsset | null>(null)
  const pageSize = 12
  const browse = useAction(({ query, offset }: { query: string; offset: number }) =>
    request<{ items: LibraryAsset[]; has_more: boolean }>(`${base}?${new URLSearchParams({ q: query, limit: String(pageSize), offset: String(offset) })}`))
  const reuse = useAction((asset: LibraryAsset) => request<ReferenceAsset>(`${base}/${encodeURIComponent(asset.id)}/reuse`, {
    method: 'POST', body: { schema_version: '1.0', project_id: projectId, expected_sha256: asset.sha256, confirm_reuse_rights: true },
  }), asset => {
    setSelected(null)
    setAdded(asset.label)
    void client.invalidateQueries({ queryKey: queryKeys.projectMedia(projectId) })
    void client.invalidateQueries({ queryKey: queryKeys.project(projectId) })
  })
  const save = useAction((asset: LibraryAsset) => request<SavedVersion>(`${base}/${encodeURIComponent(asset.id)}/versions`, {
    method: 'POST', body: { name: parent?.version?.name ?? name.trim(), expected_sha256: asset.sha256,
      parent_id: parent?.version?.id, confirm_reuse_rights: true },
  }), version => {
    setPinning(null)
    setParent(null)
    setSearch(version.name)
    browse.mutate({ query: version.name, offset: 0 })
  })
  const offset = browse.variables?.offset ?? 0
  return <details className="panel-body stack">
    <summary>Reuse a workspace reference</summary>
    <form className="stack" onSubmit={event => {
      event.preventDefault()
      setSelected(null)
      browse.mutate({ query: search.trim(), offset: 0 })
    }}>
      <Field label="Reference name"><input value={search} onChange={event => setSearch(event.target.value)} maxLength={160} /></Field>
      <button className="button" disabled={browse.isPending}>{browse.isPending ? 'Searching…' : 'Search workspace references'}</button>
    </form>
    <ErrorNotice error={browse.error} />
    <ErrorNotice error={save.error} />
    {parent?.version && <p>Choose a different upload with the same role and format for {parent.version.name} v{parent.version.number + 1}.
      <button type="button" className="button compact" onClick={() => { setParent(null); setPinning(null) }}>Cancel version</button></p>}
    {pinning && <div className="stack">
      <strong>Retain {pinning.label} in the production library</strong>
      {!parent && <Field label="Library name"><input value={name} maxLength={120} onChange={e => setName(e.target.value)} /></Field>}
      <p>Saving keeps these exact bytes and prevents deletion. Confirm you have reuse rights.</p>
      <button type="button" className="button" disabled={save.isPending || (!parent && !name.trim())}
        onClick={() => save.mutate(pinning)}>Confirm rights and retain version</button>
      <button type="button" className="button compact" onClick={() => setPinning(null)}>Cancel</button>
    </div>}
    <ErrorNotice error={reuse.error} />
    {added && <p role="status">Added {added} to project references.</p>}
    {browse.data?.items.length === 0 && <p>No reusable workspace references found.</p>}
    <ul className="stack">
      {browse.data?.items.map(asset => <li key={asset.id} className="reference-row">
        <ReferencePreview asset={asset} />
        <div className="stack">
          <strong>{asset.label}</strong>
          {asset.version ? <>
            <strong>{asset.version.name} v{asset.version.number}</strong>
            <button className="button compact" type="button" onClick={() => { setParent(asset); setPinning(null) }}>Add a new version</button>
          </> : (!parent || (parent.role === asset.role && parent.mime === asset.mime && parent.sha256 !== asset.sha256)) &&
            <button className="button compact" type="button" onClick={() => { setPinning(asset); setName(asset.label.slice(0, 120)) }}>
              {parent ? 'Choose as new version' : 'Save in production library'}</button>}
          <small>{asset.project_name} · {asset.license ?? 'Reuse authorized by uploader'}</small>
          {asset.project_id === projectId ? <span>In this project</span> :
            <button type="button" className="button compact" disabled={reuse.isPending} onClick={() => {
              setAdded('')
              setSelected(asset)
            }}>Use in this project</button>}
        </div>
      </li>)}
    </ul>
    {browse.data && <div className="actions">
      {offset > 0 && <button type="button" className="button compact" disabled={browse.isPending}
        onClick={() => browse.mutate({ query: browse.variables?.query ?? '', offset: offset - pageSize })}>Previous references</button>}
      {browse.data.has_more && <button type="button" className="button compact" disabled={browse.isPending}
        onClick={() => browse.mutate({ query: browse.variables?.query ?? '', offset: offset + pageSize })}>Next references</button>}
    </div>}
    {selected && <div className="stack">
      <p>Confirm that this project may reuse {selected.label} under its recorded license or permission.</p>
      <div className="actions">
        <button type="button" className="button compact" disabled={reuse.isPending} onClick={() => reuse.mutate(selected)}>
          {reuse.isPending ? 'Adding…' : 'Confirm reuse rights and add'}
        </button>
        <button type="button" className="button compact" disabled={reuse.isPending} onClick={() => setSelected(null)}>Cancel</button>
      </div>
    </div>}
  </details>
}

export function ProjectReferences({ id, canProduce }: { id: string; canProduce: boolean }) {
  const references = useResource<MediaList>(`/projects/${encodeURIComponent(id)}/media`)
  const [analysis, setAnalysis] = useState<ReferenceAsset | null>(null)
  const assets = references.data?.assets ?? []
  return <Panel title="Project references">
    {references.isPending && <Loading />}
    <ErrorNotice error={references.error} />
    {references.data && (assets.length ? <div className="panel-body stack">{assets.map(asset => (
      <article className="reference-row" key={asset.id}>
        <ReferencePreview asset={asset} />
        <div className="stack">
          <strong>{asset.label}</strong>
          <span>{roles[asset.role]} / {asset.rights === 'authorized_reuse' ? 'Reuse authorized' : 'Inspiration only'}</span>
          <small>{[asset.details.original_format,
            asset.details.width && asset.details.height && `${asset.details.width} × ${asset.details.height}`,
            asset.details.duration_seconds && `${asset.details.duration_seconds.toFixed(1)} s`,
            asset.details.fps && `${asset.details.fps} fps`,
            asset.details.sample_rate && `${asset.details.sample_rate / 1000} kHz`,
          ].filter(Boolean).join(' / ')}</small>
          {asset.details.visual_change_seconds?.length ? <small>
            Visual changes near {asset.details.visual_change_seconds.join(', ')} s
          </small> : null}
          {asset.details.edit_observations?.estimated_cut_seconds.length ? <small>
            Estimated cuts at {asset.details.edit_observations.estimated_cut_seconds.join(', ')} s
            {' · '}Sampled at {asset.details.edit_observations.sampling_fps} fps
          </small> : null}
          {asset.details.audio_observations ? <small>
            Audio peak {asset.details.audio_observations.peak_dbfs.toFixed(1)} dBFS
            {' · '}RMS {asset.details.audio_observations.rms_dbfs.toFixed(1)} dBFS
            {' · '}{Math.round(asset.details.audio_observations.quiet_fraction * 100)}% quiet windows
          </small> : null}
          {asset.details.palette_on_white?.length ? <div className="actions" aria-label="Color samples over white">
            {asset.details.palette_on_white.map(color => <span className="reference-color" key={color}
              style={{ backgroundColor: color }} title={color} aria-label={color} role="img" />)}
          </div> : null}
          {asset.interpretation && <p>{asset.interpretation.note}
            <small> Revision {asset.interpretation.revision} / {asset.interpretation.decision}</small>
          </p>}
          {canProduce && <ReferenceInterpretation key={asset.interpretation?.revision ?? 0} asset={asset} />}
          {canProduce && (asset.mime === 'image/png' || asset.mime === 'video/mp4' || asset.mime === 'audio/wav') && (
            <button type="button" className="button compact" onClick={() => setAnalysis(asset)}>Analyze reference</button>
          )}
        </div>
      </article>
    ))}</div> : <Empty title="No references yet" />)}
    {canProduce && references.data && (references.data.upload_ready
      ? <ReferenceUpload id={id} />
      : <p className="panel-body">Reference uploads require an available isolated media inspector.</p>)}
    {canProduce && references.data?.upload_ready && <CatalogSearch projectId={id} />}
    {canProduce && references.data && <WorkspaceReferenceLibrary projectId={id} />}
    {analysis && <PaidIntelligenceDialog subject={{ kind: "reference", projectId: id, assetId: analysis.id, audioOnly: analysis.mime === 'audio/wav' }}
      name={analysis.label} workspaceId={id} onClose={() => setAnalysis(null)}
      onApply={() => { void references.refetch() }} />}
  </Panel>
}
