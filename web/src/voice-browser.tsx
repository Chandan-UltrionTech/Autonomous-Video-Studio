import { Bookmark, DollarSign, Pause, Play, Plus, RefreshCw, ShieldAlert, Sparkles, Trash2, Volume2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { fetchSpeechAudition, request } from './api'
import type {
  CustomVoiceRecord,
  Provider,
  SpeakerCastEntry,
  SpeechEstimate,
  SpeechModel,
  VoiceConfiguration,
  VoiceIdentity,
} from './api'
import { ErrorNotice, Field, Loading, Panel, Status, useAction, useResource, words } from './ui'

type VoiceBrowserProps = {
  value: VoiceConfiguration | null
  speakerCast: Record<string, SpeakerCastEntry>
  language: string
  durationSeconds?: number
  onChange: (next: VoiceConfiguration | null) => void
  onSpeakerCastChange: (next: Record<string, SpeakerCastEntry>) => void
  isAdmin?: boolean
}

const CAST_ROLES = [
  ['narrator', 'Main narrator'],
  ['secondary_narrator', 'Secondary narrator'],
  ['character_a', 'Character A'],
  ['character_b', 'Character B'],
]

export function VoiceBrowserPanel({
  value,
  speakerCast,
  language,
  durationSeconds = 30,
  onChange,
  onSpeakerCastChange,
  isAdmin = false,
}: VoiceBrowserProps) {
  const speechProviders = useResource<Provider[]>('/speech/providers')
  const [selectedProvider, setSelectedProvider] = useState(value?.provider_id ?? '')
  const [selectedModel, setSelectedModel] = useState(value?.model_id ?? '')
  const [searchQuery, setSearchQuery] = useState('')
  const [languageFilter, setLanguageFilter] = useState('')
  const [favoritesOnly, setFavoritesOnly] = useState(false)
  const [castingRole, setCastingRole] = useState('narrator')
  const [customRoleName, setCustomRoleName] = useState('')
  const [pronWord, setPronWord] = useState('')
  const [pronSpoken, setPronSpoken] = useState('')
  const [auditionText, setAuditionText] = useState('Follow the story as we bring a small idea to life.')
  const [auditionState, setAuditionState] = useState<{
    voiceId?: string
    loading?: boolean
    playing?: boolean
    url?: string
    origin?: string
    durationSeconds?: number | null
    isPaid?: boolean
    costUsd?: number | null
    costBasis?: string
    needsConfirmation?: boolean
    error?: unknown
  }>({})
  const audioRef = useRef<HTMLAudioElement>(null)

  const models = useResource<SpeechModel[]>(
    selectedProvider ? `/speech/providers/${encodeURIComponent(selectedProvider)}/models` : '',
    { enabled: Boolean(selectedProvider) },
  )
  const voicesQuery = new URLSearchParams()
  if (selectedProvider) voicesQuery.set('provider_id', selectedProvider)
  if (selectedModel) voicesQuery.set('model_id', selectedModel)
  if (languageFilter.trim()) voicesQuery.set('language', languageFilter.trim())
  if (searchQuery.trim()) voicesQuery.set('q', searchQuery.trim())
  if (favoritesOnly) voicesQuery.set('favorites_only', 'true')

  const voices = useResource<{ voices: VoiceIdentity[]; provider_errors: { provider_id: string; message: string }[] }>(
    `/speech/voices?${voicesQuery.toString()}`,
    { enabled: Boolean(selectedProvider || favoritesOnly) },
  )
  const favorites = useResource<{ provider_id: string; voice_id: string; model_id?: string; name?: string }[]>('/speech/favorites')
  const customVoices = useResource<CustomVoiceRecord[]>('/speech/custom-voices')
  const estimate = useResource<SpeechEstimate>('/speech/pricing', { enabled: false })
  const [costEstimate, setCostEstimate] = useState<SpeechEstimate | null>(null)
  const [estimateError, setEstimateError] = useState<unknown>()

  const saveFavorites = useAction((items: { provider_id: string; voice_id: string; model_id?: string | null; name?: string }[]) =>
    request('/speech/favorites', { method: 'PUT', body: { favorites: items } }),
  )
  const saveDefaults = useAction(() =>
    request('/speech/defaults', { method: 'PUT', body: { voice_config: value, speaker_cast: speakerCast } }),
  )
  const revokeCustom = useAction((id: string) =>
    request(`/speech/custom-voices/${encodeURIComponent(id)}/revoke`, { method: 'POST' }),
  )
  const deleteCustom = useAction((id: string) =>
    request(`/speech/custom-voices/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  )
  const designCustom = useAction((body: { provider_id: string; name: string; voice_description: string; sample_text: string }) =>
    request('/speech/custom-voices/design', { method: 'POST', body }),
  )
  const cloneCustom = useAction((body: {
    provider_id: string; name: string; description: string; audio_base64: string; filename: string
    consent_verified: boolean; consent_reference: string; rights_declaration: string
  }) => request('/speech/custom-voices/clone', { method: 'POST', body }))

  useEffect(() => {
    return () => {
      if (auditionState.url) URL.revokeObjectURL(auditionState.url)
    }
  }, [auditionState.url])

  const activeProviderMeta = speechProviders.data?.find(p => p.provider_id === (value?.provider_id || selectedProvider))
  const supports = (activeProviderMeta?.supports ?? {}) as Record<string, unknown>
  const deliveryControls = Array.isArray(supports.delivery_controls) ? (supports.delivery_controls as string[]) : []

  const runEstimate = async (prov: string, mod: string | null | undefined) => {
    setEstimateError(undefined)
    try {
      const res = await request<SpeechEstimate>('/speech/estimate', {
        method: 'POST',
        body: { provider_id: prov, model_id: mod ?? undefined, duration_seconds: durationSeconds },
      })
      setCostEstimate(res)
    } catch (err) {
      setEstimateError(err)
    }
  }

  const selectVoice = (voice: VoiceIdentity) => {
    const modelId = selectedModel || voice.compatible_models[0] || (activeProviderMeta?.limits?.default_model ?? null)
    const nextConfig: VoiceConfiguration = {
      ...(value ?? { provider_id: voice.provider_id, voice_id: voice.voice_id, language }),
      provider_id: voice.provider_id,
      model_id: modelId,
      voice_id: voice.voice_id,
      language: value?.language || language || 'en',
      custom_voice_record_id: voice.custom_voice_record_id ?? null,
    }
    onChange(nextConfig)
    void runEstimate(voice.provider_id, modelId)
  }

  const assignCastRole = (voice: VoiceIdentity) => {
    const roleId = castingRole === '__custom__'
      ? customRoleName.trim().toLowerCase().replace(/[^a-z0-9_-]+/g, '_')
      : castingRole
    if (!roleId) return
    const modelId = selectedModel || voice.compatible_models[0] || null
    onSpeakerCastChange({
      ...speakerCast,
      [roleId]: {
        speaker_id: roleId,
        label: castingRole === '__custom__' ? customRoleName.trim() : words(roleId),
        provider_id: voice.provider_id,
        model_id: modelId,
        voice_id: voice.voice_id,
        language: value?.language || language || 'en',
      },
    })
  }

  const triggerAudition = async (voice: VoiceIdentity, confirmPaid = false) => {
    if (auditionState.voiceId === voice.voice_id && auditionState.url && !confirmPaid) {
      const el = audioRef.current
      if (el) {
        if (el.paused) {
          void el.play()
          setAuditionState(prev => ({ ...prev, playing: true }))
        } else {
          el.pause()
          setAuditionState(prev => ({ ...prev, playing: false }))
        }
        return
      }
    }
    if (!voice.has_free_preview && !confirmPaid) {
      setAuditionState({ voiceId: voice.voice_id, needsConfirmation: true })
      return
    }
    if (auditionState.url) URL.revokeObjectURL(auditionState.url)
    setAuditionState({ voiceId: voice.voice_id, loading: true, needsConfirmation: false })
    try {
      const modelId = selectedModel || voice.compatible_models[0] || null
      const res = await fetchSpeechAudition({
        provider_id: voice.provider_id,
        model_id: modelId,
        voice_id: voice.voice_id,
        language: value?.language || language || 'en',
        text: auditionText,
        voice_config: value && value.voice_id === voice.voice_id ? value : null,
        confirm_paid_preview: confirmPaid,
      })
      setAuditionState({
        voiceId: voice.voice_id,
        loading: false,
        playing: true,
        url: res.blobUrl,
        origin: res.origin,
        durationSeconds: res.durationSeconds,
        isPaid: res.isPaid,
        costUsd: res.costUsd,
        costBasis: res.costBasis,
      })
    } catch (err) {
      setAuditionState({ voiceId: voice.voice_id, loading: false, error: err })
    }
  }

  const toggleFavorite = (voice: VoiceIdentity) => {
    const current = favorites.data ?? []
    const exists = current.some(f => f.provider_id === voice.provider_id && f.voice_id === voice.voice_id)
    const next = exists
      ? current.filter(f => !(f.provider_id === voice.provider_id && f.voice_id === voice.voice_id))
      : [...current, { provider_id: voice.provider_id, voice_id: voice.voice_id, model_id: selectedModel || undefined, name: voice.name }]
    saveFavorites.mutate(next)
  }

  const updateConfig = (patch: Partial<VoiceConfiguration>) => {
    if (!value) return
    onChange({ ...value, ...patch })
  }

  return <details className="data-details">
    <summary><Volume2 size={15} aria-hidden /> Professional voice browser, speaker casting & audio direction</summary>
    <div className="stack" style={{ marginTop: 12 }}>
      <ErrorNotice error={speechProviders.error || models.error || voices.error || estimateError || estimate.error} />
      <div className="form-grid">
        <Field label="Speech provider">
          <select
            aria-label="Speech provider"
            value={selectedProvider}
            onChange={event => {
              const pid = event.target.value
              setSelectedProvider(pid)
              setSelectedModel('')
              if (!pid) onChange(null)
            }}
          >
            <option value="">Automatic / template default</option>
            {speechProviders.data?.map(p => (
              <option key={p.provider_id} value={p.provider_id} disabled={p.status === 'unsupported'}>
                {p.label} ({words(p.status.toLowerCase())})
              </option>
            ))}
          </select>
        </Field>
        {selectedProvider && <Field label="Speech model">
          <select
            aria-label="Speech model"
            value={selectedModel}
            onChange={event => {
              const mid = event.target.value
              setSelectedModel(mid)
              if (value && value.provider_id === selectedProvider) {
                updateConfig({ model_id: mid || null })
                void runEstimate(selectedProvider, mid || null)
              }
            }}
          >
            <option value="">Provider default</option>
            {models.data?.map(m => (
              <option key={m.model_id} value={m.model_id}>
                {m.name}{m.deprecated ? ' (retiring)' : ''}
              </option>
            ))}
          </select>
        </Field>}
      </div>

      {activeProviderMeta && <div className="within-field">
        <Status value={activeProviderMeta.status} />
        {activeProviderMeta.reason && <small>{activeProviderMeta.reason}</small>}
      </div>}

      <div className="form-grid">
        <Field label="Search voices"><input value={searchQuery} onChange={e => setSearchQuery(e.target.value)} placeholder="Search voice name or ID" /></Field>
        <Field label="Filter language"><input value={languageFilter} onChange={e => setLanguageFilter(e.target.value)} placeholder="e.g. en, hi, es" /></Field>
      </div>
      <div className="actions">
        <label className="check"><input type="checkbox" checked={favoritesOnly} onChange={e => setFavoritesOnly(e.target.checked)} /> Favorites only</label>
        <Field label="Preview line">
          <input value={auditionText} maxLength={180} onChange={e => setAuditionText(e.target.value)} />
        </Field>
      </div>

      {voices.isFetching && <Loading />}
      {voices.data?.provider_errors?.map(err => (
        <p key={err.provider_id} className="notice attention">{words(err.provider_id)}: {err.message}</p>
      ))}

      {voices.data && voices.data.voices.length > 0 && <div className="stack">
        {voices.data.voices.slice(0, 30).map(voice => {
          const isSelected = value?.provider_id === voice.provider_id && value?.voice_id === voice.voice_id
          const isAuditionTarget = auditionState.voiceId === voice.voice_id
          const metaPairs = Object.entries(voice.verified_metadata ?? {}).slice(0, 4)
          return <article key={`${voice.provider_id}:${voice.voice_id}`} className={`evidence ${isSelected ? 'selected-voice' : ''}`}>
            <div className="list-row">
              <div>
                <strong>{voice.name}</strong>{' '}
                <small>({words(voice.provider_id)}{voice.is_custom ? ` · ${voice.custom_kind ?? 'custom'}` : ''})</small>
                <div>
                  <small>Languages: {voice.languages.slice(0, 6).join(', ') || 'Provider default'}</small>
                  {metaPairs.length > 0 && <small> · {metaPairs.map(([k, v]) => `${k}: ${String(v)}`).join(', ')}</small>}
                </div>
              </div>
              <div className="actions">
                <button
                  type="button"
                  className="button compact"
                  aria-label={`Audition ${voice.name}`}
                  disabled={isAuditionTarget && auditionState.loading}
                  onClick={() => void triggerAudition(voice, false)}
                >
                  {isAuditionTarget && auditionState.playing ? <Pause size={14} aria-hidden /> : <Play size={14} aria-hidden />}
                  {isAuditionTarget && auditionState.loading ? 'Loading…' : isAuditionTarget && auditionState.playing ? 'Pause' : 'Preview'}
                </button>
                <button
                  type="button"
                  className="button compact"
                  aria-pressed={Boolean(voice.favorite)}
                  onClick={() => toggleFavorite(voice)}
                >
                  <Bookmark size={14} aria-hidden />{voice.favorite ? 'Saved' : 'Save'}
                </button>
                <button
                  type="button"
                  className={`button compact ${isSelected ? 'primary' : ''}`}
                  onClick={() => selectVoice(voice)}
                >
                  {isSelected ? 'Selected narrator' : 'Use narrator'}
                </button>
                <button type="button" className="button compact" onClick={() => assignCastRole(voice)}>
                  Assign to cast role
                </button>
              </div>
            </div>
            {isAuditionTarget && auditionState.needsConfirmation && <div className="notice attention">
              <span>This voice requires paid provider synthesis for a live preview.</span>
              <button type="button" className="button compact primary" onClick={() => void triggerAudition(voice, true)}>
                Generate paid preview
              </button>
            </div>}
            {isAuditionTarget && Boolean(auditionState.error) && <ErrorNotice error={auditionState.error} />}
            {isAuditionTarget && auditionState.url && <div className="stack">
              <audio
                ref={audioRef}
                src={auditionState.url}
                controls
                autoPlay
                onPlay={() => setAuditionState(prev => ({ ...prev, playing: true }))}
                onPause={() => setAuditionState(prev => ({ ...prev, playing: false }))}
                onEnded={() => setAuditionState(prev => ({ ...prev, playing: false }))}
              />
              <small>
                Origin: {auditionState.origin}
                {auditionState.durationSeconds !== null && auditionState.durationSeconds !== undefined && ` · ${auditionState.durationSeconds}s`}
                {auditionState.isPaid ? ` · Paid preview (${auditionState.costUsd !== null ? `$${auditionState.costUsd}` : auditionState.costBasis})` : ' · Free preview'}
              </small>
            </div>}
          </article>
        })}
      </div>}

      {value && <Panel title={`Selected narrator: ${value.voice_id} (${words(value.provider_id)})`}>
        <div className="panel-body stack">
          <div className="form-grid">
            <Field label="Speaking language">
              <input value={value.language} maxLength={30} onChange={e => updateConfig({ language: e.target.value })} />
            </Field>
            {deliveryControls.includes('speaking_rate') && <Field label="Speaking rate (0.5 - 2.0)">
              <input
                type="number"
                min={0.5}
                max={2.0}
                step={0.05}
                value={value.speaking_rate ?? ''}
                placeholder="1.0"
                onChange={e => updateConfig({ speaking_rate: e.target.value ? Number(e.target.value) : null })}
              />
            </Field>}
            {deliveryControls.includes('style') && <Field label="Delivery style">
              <input value={value.style ?? ''} maxLength={80} placeholder="e.g. documentary, cheerful" onChange={e => updateConfig({ style: e.target.value || null })} />
            </Field>}
            {deliveryControls.includes('emotion') && <Field label="Emotion">
              <input value={value.emotion ?? ''} maxLength={80} placeholder="e.g. curious, calm" onChange={e => updateConfig({ emotion: e.target.value || null })} />
            </Field>}
            {deliveryControls.includes('pitch') && <Field label="Pitch (semitones, -12 to +12)">
              <input
                type="number"
                min={-12}
                max={12}
                step={0.5}
                value={value.pitch ?? ''}
                onChange={e => updateConfig({ pitch: e.target.value ? Number(e.target.value) : null })}
              />
            </Field>}
            {deliveryControls.includes('stability') && <Field label="Stability (0 - 1)">
              <input
                type="number"
                min={0}
                max={1}
                step={0.05}
                value={value.stability ?? ''}
                onChange={e => updateConfig({ stability: e.target.value ? Number(e.target.value) : null })}
              />
            </Field>}
            {deliveryControls.includes('similarity_boost') && <Field label="Similarity boost (0 - 1)">
              <input
                type="number"
                min={0}
                max={1}
                step={0.05}
                value={value.similarity_boost ?? ''}
                onChange={e => updateConfig({ similarity_boost: e.target.value ? Number(e.target.value) : null })}
              />
            </Field>}
            {deliveryControls.includes('expressiveness') && <Field label="Expressiveness / style intensity (0 - 1)">
              <input
                type="number"
                min={0}
                max={1}
                step={0.05}
                value={value.expressiveness ?? ''}
                onChange={e => updateConfig({ expressiveness: e.target.value ? Number(e.target.value) : null })}
              />
            </Field>}
          </div>

          {deliveryControls.includes('delivery_instructions') && <Field label="Delivery instructions">
            <textarea
              rows={2}
              maxLength={400}
              value={value.delivery_instructions ?? ''}
              onChange={e => updateConfig({ delivery_instructions: e.target.value || null })}
              placeholder="Warm, articulate narrator; pause briefly before key takeaways."
            />
          </Field>}

          {Boolean(supports.pronunciation_dictionary) && <Field label="Provider pronunciation dictionary ID (optional)">
            <input
              value={value.pronunciation_dictionary_id ?? ''}
              maxLength={160}
              onChange={e => updateConfig({ pronunciation_dictionary_id: e.target.value || null })}
              placeholder="dict_id:version_id"
            />
          </Field>}

          <div className="stack">
            <strong>Pronunciation overrides</strong>
            <div className="form-grid">
              <Field label="Term / proper noun"><input value={pronWord} onChange={e => setPronWord(e.target.value)} placeholder="e.g. Varanasi" /></Field>
              <Field label="Spoken form"><input value={pronSpoken} onChange={e => setPronSpoken(e.target.value)} placeholder="e.g. Vaa-raa-na-see" /></Field>
            </div>
            <div>
              <button
                type="button"
                className="button compact"
                disabled={!pronWord.trim() || !pronSpoken.trim()}
                onClick={() => {
                  updateConfig({ pronunciations: { ...(value.pronunciations ?? {}), [pronWord.trim()]: pronSpoken.trim() } })
                  setPronWord('')
                  setPronSpoken('')
                }}
              >
                <Plus size={14} aria-hidden />Add pronunciation
              </button>
            </div>
            {value.pronunciations && Object.keys(value.pronunciations).length > 0 && <ul className="file-list">
              {Object.entries(value.pronunciations).map(([term, spoken]) => (
                <li key={term}>
                  <span><strong>{term}</strong> → {spoken}</span>
                  <button
                    type="button"
                    className="button compact danger"
                    onClick={() => {
                      const next = { ...(value.pronunciations ?? {}) }
                      delete next[term]
                      updateConfig({ pronunciations: next })
                    }}
                  >Remove</button>
                </li>
              ))}
            </ul>}
          </div>

          {costEstimate && <div className="notice">
            <DollarSign size={15} aria-hidden />
            <span>
              Estimated narration cost ({durationSeconds}s / ~{costEstimate.characters} chars):{' '}
              <strong>{costEstimate.estimated_usd !== null ? `$${costEstimate.estimated_usd.toFixed(4)}` : 'Pricing unavailable'}</strong>
              {' '}({costEstimate.basis}) — {costEstimate.notes}
            </span>
          </div>}

          <div className="actions">
            <button type="button" className="button compact" onClick={() => void runEstimate(value.provider_id, value.model_id)}>
              <RefreshCw size={14} aria-hidden />Refresh cost estimate
            </button>
            {isAdmin && <button type="button" className="button compact" disabled={saveDefaults.isPending} onClick={() => saveDefaults.mutate()}>
              Save as workspace speech default
            </button>}
            {saveDefaults.isSuccess && <small>Workspace speech defaults saved.</small>}
            <button type="button" className="button compact danger" onClick={() => onChange(null)}>Clear explicit voice config</button>
          </div>
          <ErrorNotice error={saveDefaults.error} />
        </div>
      </Panel>}

      <Panel title="Multi-speaker casting">
        <div className="panel-body stack">
          <p className="muted">Choose a cast role above, then click &ldquo;Assign to cast role&rdquo; on any discovered voice.</p>
          <div className="form-grid">
            <Field label="Target cast role">
              <select value={castingRole} onChange={e => setCastingRole(e.target.value)}>
                {CAST_ROLES.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
                <option value="__custom__">Custom named character…</option>
              </select>
            </Field>
            {castingRole === '__custom__' && <Field label="Character identifier">
              <input value={customRoleName} onChange={e => setCustomRoleName(e.target.value)} placeholder="e.g. professor_maya" />
            </Field>}
          </div>
          {Object.keys(speakerCast).length > 0 ? <ul className="file-list">
            {Object.entries(speakerCast).map(([role, entry]) => (
              <li key={role}>
                <span>
                  <strong>{entry.label || words(role)}</strong>: {entry.voice_id} ({words(entry.provider_id)}
                  {entry.model_id ? ` / ${entry.model_id}` : ''})
                </span>
                <button
                  type="button"
                  className="button compact danger"
                  onClick={() => {
                    const next = { ...speakerCast }
                    delete next[role]
                    onSpeakerCastChange(next)
                  }}
                >
                  <Trash2 size={14} aria-hidden />Remove
                </button>
              </li>
            ))}
          </ul> : <small>No per-character overrides assigned. The selected narrator voice handles all spoken lines.</small>}
        </div>
      </Panel>

      <details className="data-details">
        <summary><Sparkles size={15} aria-hidden /> Custom voices &amp; consent-verified voice replication</summary>
        <div className="stack" style={{ marginTop: 10 }}>
          <ErrorNotice error={customVoices.error || designCustom.error || cloneCustom.error || revokeCustom.error || deleteCustom.error} />
          {customVoices.data && customVoices.data.length > 0 && <ul className="file-list">
            {customVoices.data.map(cv => (
              <li key={cv.id}>
                <span>
                  <strong>{cv.name}</strong> ({words(cv.kind)} · {words(cv.provider_id)})
                  <small>Consent: {words(cv.consent_status)} · Status: {words(cv.status)}</small>
                </span>
                <div className="actions">
                  {cv.status === 'ready' && <button type="button" className="button compact" onClick={() => revokeCustom.mutate(cv.id)}>Revoke</button>}
                  {cv.status !== 'deleted' && <button type="button" className="button compact danger" onClick={() => deleteCustom.mutate(cv.id)}>Delete</button>}
                </div>
              </li>
            ))}
          </ul>}
          <div className="notice attention">
            <ShieldAlert size={15} aria-hidden />
            <span>Identifiable voice replication is disabled unless workspace compliance policy enables it and verifiable consent is recorded.</span>
          </div>
          <div className="form-grid">
            <div className="stack">
              <strong>Design synthetic voice (ElevenLabs)</strong>
              <Field label="Voice name"><input id="design-name" placeholder="Studio Documentary Warm" /></Field>
              <Field label="Description"><textarea id="design-desc" rows={2} placeholder="Calm, clear mid-register documentary narrator..." /></Field>
              <button
                type="button"
                className="button compact"
                disabled={designCustom.isPending}
                onClick={() => {
                  const nameEl = document.getElementById('design-name') as HTMLInputElement | null
                  const descEl = document.getElementById('design-desc') as HTMLTextAreaElement | null
                  if (nameEl?.value && descEl?.value) {
                    designCustom.mutate({
                      provider_id: 'elevenlabs',
                      name: nameEl.value,
                      voice_description: descEl.value,
                      sample_text: 'Hello, this is a synthetic studio voice test designed for clear video narration.',
                    })
                  }
                }}
              >Create synthetic voice</button>
            </div>
            {isAdmin && <div className="stack">
              <strong>Clone voice (explicit consent required)</strong>
              <Field label="Voice name"><input id="clone-name" placeholder="Authorized Narrator" /></Field>
              <Field label="Consent reference"><input id="clone-ref" placeholder="Signed release ID / URL" /></Field>
              <Field label="Rights declaration"><input id="clone-rights" placeholder="Recorded speaker gave explicit written consent..." /></Field>
              <Field label="Audio sample (WAV/MP3)"><input id="clone-file" type="file" accept="audio/*" /></Field>
              <label className="check"><input id="clone-consent" type="checkbox" /> I verify explicit, documented speaker consent</label>
              <button
                type="button"
                className="button compact"
                disabled={cloneCustom.isPending}
                onClick={async () => {
                  const nameEl = document.getElementById('clone-name') as HTMLInputElement | null
                  const refEl = document.getElementById('clone-ref') as HTMLInputElement | null
                  const rightsEl = document.getElementById('clone-rights') as HTMLInputElement | null
                  const consentEl = document.getElementById('clone-consent') as HTMLInputElement | null
                  const fileEl = document.getElementById('clone-file') as HTMLInputElement | null
                  const file = fileEl?.files?.[0]
                  if (!file || !nameEl?.value || !refEl?.value || !rightsEl?.value) return
                  const bytes = new Uint8Array(await file.arrayBuffer())
                  let binary = ''
                  bytes.forEach(b => { binary += String.fromCharCode(b) })
                  cloneCustom.mutate({
                    provider_id: 'elevenlabs',
                    name: nameEl.value,
                    description: 'Authorized studio voice',
                    audio_base64: btoa(binary),
                    filename: file.name,
                    consent_verified: Boolean(consentEl?.checked),
                    consent_reference: refEl.value,
                    rights_declaration: rightsEl.value,
                  })
                }}
              >Submit consent-verified clone</button>
            </div>}
          </div>
        </div>
      </details>
    </div>
  </details>
}
