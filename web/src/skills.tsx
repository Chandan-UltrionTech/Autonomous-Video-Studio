import { useState } from 'react'
import type { ChangeEvent, FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { PRODUCT_INITIALS } from './branding'
import { request } from './api'
import type { SkillDryRunResult, SkillPackageInfo, SkillsLibraryResponse, SkillVersionInfo } from './api'
import { Empty, ErrorNotice, Field, Heading, Loading, Panel, Status, useAction, useResource } from './ui'

type Skill = {
  id: string; name: string; version: string; description: string; sha256?: string
  publisher: string; trust: string; compatible_providers: string[]; permissions: string[]
  supported_roles?: string[]
}

export function SkillChoices({ provider, selected }: { provider: string; selected: string[] }) {
  const skills = useResource<Skill[]>('/skills')
  if (skills.isPending) return <Loading />
  if (skills.error) return <ErrorNotice error={skills.error} />
  if (!skills.data?.length) return null
  return <fieldset className="field-box">
    <legend>Coding agent skills</legend>
    {skills.data.map(skill => <SkillChoice key={skill.id} skill={skill} compatible={provider === 'auto' || skill.compatible_providers.includes(provider)}
      selected={selected.includes(skill.id)} />)}
    <Link className="text-link" to="/skills">View skill library</Link>
  </fieldset>
}

function SkillChoice({ skill, compatible, selected }: { skill: Skill; compatible: boolean; selected: boolean }) {
  const [checked, setChecked] = useState(selected)
  return <div className="stack skill-choice">
    <label className="check"><input type="checkbox" name="skill_ids" value={skill.id} checked={checked}
      onChange={event => setChecked(event.target.checked)} disabled={!compatible && !checked} />{skill.name}</label>
    <small>{compatible ? skill.description : 'Select a compatible coding provider to use this skill.'}</small>
  </div>
}

function PackageCard({ pkg, canManage, canReview }: { pkg: SkillPackageInfo; canManage: boolean; canReview: boolean }) {
  const [dryRole, setDryRole] = useState(pkg.active_version?.supported_roles?.[0] ?? 'video_coder')
  const [dryResult, setDryResult] = useState<SkillDryRunResult>()
  const testRun = useAction(() => request<SkillDryRunResult>(`/skills/${encodeURIComponent(pkg.id)}/test`, {
    method: 'POST',
    body: { version_id: pkg.active_version_id, role: dryRole, provider: 'self_managed_openai' },
  }), data => setDryResult(data))
  const toggleStatus = useAction((nextStatus: 'active' | 'disabled' | 'archived') =>
    request(`/skills/${encodeURIComponent(pkg.id)}`, { method: 'PATCH', body: { status: nextStatus } }))
  const rollback = useAction((versionId: string) =>
    request(`/skills/${encodeURIComponent(pkg.id)}/rollback`, { method: 'POST', body: { version_id: versionId } }))

  const active = pkg.active_version
  return <article className="platform-card stack">
    <div className="list-row">
      <div>
        <strong>{pkg.name}</strong> <small>({pkg.slug} · {pkg.scope})</small>
        <p>{pkg.description}</p>
      </div>
      <Status value={pkg.status} />
    </div>
    {active && <>
      <div className="within-field">
        <small>Version {active.version_label}</small>
        <small>· {active.execution_policy === 'instruction_only' ? 'Instruction-only (scripts non-executable)' : active.execution_policy}</small>
        <small>· License: {pkg.license}</small>
        <Status value={active.approval_status} />
      </div>
      <small>Roles: {active.supported_roles.join(', ')} · Providers: {active.compatible_providers.join(', ')}</small>
      {active.security_warnings.map((w, idx) => (
        <p key={idx} className={`notice ${w.severity === 'high' ? 'danger' : 'attention'}`}>{w.message}</p>
      ))}
      <div className="checksum"><span>SHA-256</span><code>{active.package_sha256.slice(0, 20)}…</code></div>
    </>}
    <ErrorNotice error={testRun.error || toggleStatus.error || rollback.error} />
    <div className="actions">
      <a className="button compact" href={`/api/v1/skills/${encodeURIComponent(pkg.id)}/download`} download>Download archive</a>
      <select aria-label={`Dry-run role for ${pkg.name}`} value={dryRole} onChange={e => setDryRole(e.target.value)}>
        {['director', 'screenwriter', 'storyboard', 'video_coder', 'critic', 'audio_director'].map(r => <option key={r} value={r}>{r}</option>)}
      </select>
      <button type="button" className="button compact" disabled={testRun.isPending} onClick={() => testRun.mutate()}>
        {testRun.isPending ? 'Testing…' : 'Dry-run test ($0)'}
      </button>
      {canManage && (pkg.status === 'active'
        ? <button type="button" className="button compact" onClick={() => toggleStatus.mutate('disabled')}>Disable</button>
        : <button type="button" className="button compact" onClick={() => toggleStatus.mutate('active')}>Enable</button>)}
      {canManage && pkg.status !== 'archived' && <button type="button" className="button compact danger" onClick={() => toggleStatus.mutate('archived')}>Archive</button>}
    </div>
    {active?.approval_status === 'pending_review' && <small>Awaiting a workspace administrator’s security review.</small>}
    {active?.approval_status === 'flagged' && <small>Quarantined. Correct the listed issues and submit a new version.</small>}
    {(pkg.versions.length > 1 || canReview) && <details className="data-details">
      <summary>Version history &amp; rollback ({pkg.versions.length})</summary>
      <div className="stack">
        {pkg.versions.map(v => <div key={v.id} className="list-row">
          <small>v{v.version_label} · {v.package_sha256.slice(0, 12)}… · {v.approval_status}</small>
          {v.id === pkg.active_version_id ? <Status value="active" /> : canManage && (
            <button type="button" className="button compact" disabled={rollback.isPending} onClick={() => rollback.mutate(v.id)}>Rollback to v{v.version_label}</button>
          )}
          {canReview && v.approval_status === 'approved' && <SecurityDecision version={v} />}
        </div>)}
      </div>
    </details>}
    {dryResult && <div className="stack">
      <small><strong>Dry-run ($0.00):</strong> Role supported: {dryResult.role_supported ? 'Yes' : 'No'} · Provider compatible: {dryResult.provider_compatible ? 'Yes' : 'No'} · ~{dryResult.estimated_prompt_tokens} prompt tokens</small>
      <pre className="skill-preview">{dryResult.rendered_system_preview}</pre>
      <small className="muted">{dryResult.advisory_note}</small>
    </div>}
  </article>
}

function SecurityDecision({ version }: { version: SkillVersionInfo }) {
  const [reason, setReason] = useState('')
  const review = useAction((decision: 'approved' | 'rejected' | 'revoked') =>
    request(`/skills/${encodeURIComponent(version.package_id)}/versions/${encodeURIComponent(version.id)}/security-review`, {
      method: 'POST',
      body: { decision, package_sha256: version.package_sha256, reason: reason.trim() },
    }))
  const disabled = !reason.trim() || review.isPending
  return <div className="stack">
    <Field label="Review reason"><input value={reason} maxLength={1000} onChange={event => setReason(event.target.value)} /></Field>
    <ErrorNotice error={review.error} />
    <div className="actions">
      {version.approval_status === 'approved'
        ? <button type="button" className="button compact danger" disabled={disabled} onClick={() => review.mutate('revoked')}>Revoke approval</button>
        : <>
          {version.approval_status === 'pending_review' && <button type="button" className="button compact primary" disabled={disabled} onClick={() => review.mutate('approved')}>Approve version</button>}
          <button type="button" className="button compact" disabled={disabled} onClick={() => review.mutate('rejected')}>Reject version</button>
        </>}
    </div>
  </div>
}

export function SkillsPage({ canReview }: { canReview: boolean }) {
  const [tab, setTab] = useState<'built_in' | 'my' | 'team' | 'import' | 'security'>('my')
  const library = useResource<SkillsLibraryResponse>('/skills/library')
  const legacySkills = useResource<Skill[]>('/skills')
  const security = useResource<(SkillVersionInfo & { package_name: string; scope: string })[]>(
    '/skills/security-review', { enabled: canReview && tab === 'security' },
  )

  const [slug, setSlug] = useState('')
  const [description, setDescription] = useState('')
  const [instructions, setInstructions] = useState('')
  const [scope, setScope] = useState<'personal' | 'team'>('personal')
  const [importScope, setImportScope] = useState<'personal' | 'team'>('personal')

  const createSkill = useAction((event: FormEvent) => {
    event.preventDefault()
    return request('/skills', {
      method: 'POST',
      body: { slug, description, instructions, scope },
    })
  }, () => { setSlug(''); setDescription(''); setInstructions(''); setTab(scope === 'team' ? 'team' : 'my') })

  const uploadFile = useAction(async (file: File) => {
    const res = await fetch(`/api/v1/skills/import?filename=${encodeURIComponent(file.name)}&scope=${encodeURIComponent(importScope)}`, {
      method: 'POST',
      headers: { 'Content-Type': file.name.endsWith('.zip') ? 'application/zip' : 'text/markdown', 'X-Studio-Request': '1' },
      credentials: 'same-origin',
      body: file,
    })
    const payload = await res.json().catch(() => ({}))
    if (!res.ok) throw new Error(payload?.error?.message ?? 'Import failed')
    return payload.data
  }, () => setTab(importScope === 'team' ? 'team' : 'my'))

  const onFilePick = (event: ChangeEvent<HTMLInputElement>) => {
    const f = event.target.files?.[0]
    if (f) uploadFile.mutate(f)
  }

  const builtIn = Array.isArray(library.data?.built_in) ? library.data.built_in : (Array.isArray(legacySkills.data) ? legacySkills.data : [])
  const mySkills = Array.isArray(library.data?.my_skills) ? library.data.my_skills : []
  const teamSkills = Array.isArray(library.data?.team_skills) ? library.data.team_skills : []

  return <>
    <Heading title="Agent skills" description="Import Agent Skills (.zip or SKILL.md), author instruction-only guidelines, test compatibility at $0 cost, and export owned packages."
      actions={<Link className="button primary" to="/create">Use in a new video</Link>} />
    <div className="tabs" role="tablist" aria-label="Skill categories">
      <button type="button" role="tab" aria-selected={tab === 'my'} className="button compact" onClick={() => setTab('my')}>My Skills ({mySkills.length})</button>
      <button type="button" role="tab" aria-selected={tab === 'team'} className="button compact" onClick={() => setTab('team')}>Team Library ({teamSkills.length})</button>
      <button type="button" role="tab" aria-selected={tab === 'built_in'} className="button compact" onClick={() => setTab('built_in')}>Built-in Skills ({builtIn.length})</button>
      <button type="button" role="tab" aria-selected={tab === 'import'} className="button compact" onClick={() => setTab('import')}>Import / Create</button>
      {canReview && <button type="button" role="tab" aria-selected={tab === 'security'} className="button compact" onClick={() => setTab('security')}>Security review</button>}
    </div>

    {(library.isPending && legacySkills.isPending) && <Loading />}
    <ErrorNotice error={library.error || legacySkills.error} />

    {tab === 'my' && <Panel title="My private skills">
      <div className="panel-body stack">
        {mySkills.length === 0 ? <Empty title="No personal skills yet" description="Import a SKILL.md / .zip package or create one in Import / Create." />
          : mySkills.map(pkg => <PackageCard key={pkg.id} pkg={pkg} canManage canReview={canReview} />)}
      </div>
    </Panel>}

    {tab === 'team' && <Panel title="Team shared skill library">
      <div className="panel-body stack">
        {teamSkills.length === 0 ? <Empty title="No team skills yet" description="Admins can publish shared workspace skills for specialist teams." />
          : teamSkills.map(pkg => <PackageCard key={pkg.id} pkg={pkg} canManage={canReview} canReview={canReview} />)}
      </div>
    </Panel>}

    {tab === 'security' && canReview && <Panel title="Skill security review">
      <div className="panel-body stack">
        {security.isPending && <Loading />}
        <ErrorNotice error={security.error} />
        {security.data?.length === 0 && <Empty title="No versions awaiting review" />}
        {security.data?.map(version => <article key={version.id} className="platform-card stack">
          <strong>{version.package_name} · {version.scope} · v{version.version_label}</strong>
          <Status value={version.approval_status} />
          <code>{version.package_sha256}</code>
          <pre className="skill-preview">{version.instructions}</pre>
          {version.security_warnings.map(warning => <small key={warning.code}>{warning.message}</small>)}
          <SecurityDecision version={version} />
        </article>)}
      </div>
    </Panel>}

    {tab === 'built_in' && <Panel title="Built-in & specialist skills">
      <div className="panel-body stack">
        {builtIn.length === 0 ? <Empty title="No built-in skills" /> : builtIn.map(skill => <article key={skill.id} className="platform-card stack">
          <div><h3>{skill.name}</h3><p>{skill.description}</p></div>
          <dl className="detail-grid">
            <div><dt>Publisher</dt><dd>{skill.publisher}</dd></div><div><dt>Version</dt><dd>{skill.version}</dd></div>
            <div><dt>Compatible providers</dt><dd>{skill.compatible_providers.join(', ')}</dd></div>
            {skill.supported_roles?.length ? <div><dt>Specialist roles</dt><dd>{skill.supported_roles.join(', ')}</dd></div> : null}
          </dl>
        </article>)}
      </div>
    </Panel>}

    {tab === 'import' && <div className="stack">
      <Panel title="Import external skill package (.zip or SKILL.md)">
        <div className="panel-body stack">
          <p className="muted">Imported packages are scanned for traversal, symlinks, zip bombs, and injection risks. Uploaded scripts are stored for inspection only and never run on {PRODUCT_INITIALS} hosts.</p>
          <Field label="Library scope"><select value={importScope} onChange={e => setImportScope(e.target.value as 'personal' | 'team')}>
            <option value="personal">My Skills (personal)</option>
            {canReview && <option value="team">Team Library (workspace)</option>}
          </select></Field>
          <Field label="Select .zip or SKILL.md file"><input type="file" accept=".zip,.md,text/markdown,application/zip" onChange={onFilePick} /></Field>
          <ErrorNotice error={uploadFile.error} />
          {uploadFile.isPending && <Loading />}
        </div>
      </Panel>
      <Panel title="Author new instruction-only skill">
        <form className="panel-body stack" onSubmit={e => createSkill.mutate(e)}>
          <div className="form-grid">
            <Field label="Skill slug" hint="Lowercase kebab-case (e.g. brand-typography)"><input value={slug} onChange={e => setSlug(e.target.value)} required pattern="[a-z0-9]+(?:-[a-z0-9]+)*" maxLength={64} /></Field>
            <Field label="Scope"><select value={scope} onChange={e => setScope(e.target.value as 'personal' | 'team')}>
              <option value="personal">My Skills (personal)</option>
              {canReview && <option value="team">Team Library (workspace)</option>}
            </select></Field>
          </div>
          <Field label="Short description"><input value={description} onChange={e => setDescription(e.target.value)} required maxLength={1024} /></Field>
          <Field label="SKILL.md instructions"><textarea rows={5} value={instructions} onChange={e => setInstructions(e.target.value)} required placeholder="Write clear guidance for specialists..." /></Field>
          <ErrorNotice error={createSkill.error} />
          <div className="actions"><button className="button primary" disabled={createSkill.isPending}>{createSkill.isPending ? 'Saving skill…' : 'Save skill'}</button></div>
        </form>
      </Panel>
    </div>}
  </>
}
