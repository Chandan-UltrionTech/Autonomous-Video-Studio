import { Pause, Play } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'

export const styleLabels = {
  motion_graphics: 'Motion graphics',
  mascot: '2D mascot',
  doodle: 'Doodle',
  comics: 'Motion comics',
  animated_documentary: 'Animated documentary',
  custom: 'Custom coded style',
}

type Style = keyof typeof styleLabels

const descriptions: Record<Style, string> = {
  motion_graphics: 'Geometric motion for charts and abstract ideas.',
  mascot: 'Expressive characters for explainers.',
  doodle: 'Hand-drawn motion for step-by-step lessons.',
  comics: 'Illustrated panels for scenes and reveals.',
  animated_documentary: 'Layered environments and camera movement.',
  custom: 'Topic-specific animation for unusual subjects.',
}

function canAutoplayPreview() {
  const { connection } = navigator as Navigator & { connection?: { saveData?: boolean } }
  return !connection?.saveData && !window.matchMedia('(prefers-reduced-motion: reduce), (prefers-reduced-data: reduce)').matches
}

export function StylePreviews() {
  const [preview, setPreview] = useState<{ style: Style; explicit: boolean }>()
  const [unavailable, setUnavailable] = useState<Style>()
  const video = useRef<HTMLVideoElement>(null)
  useEffect(() => {
    if (!preview || !video.current) return
    let current = true
    const element = video.current
    void element.play().catch(() => { if (current) setUnavailable(preview.style) })
    return () => { current = false; element.pause() }
  }, [preview])
  const startPreview = (style: Style) => {
    if (!canAutoplayPreview()) return
    setUnavailable(undefined)
    setPreview(current => current?.explicit || current?.style === style ? current : { style, explicit: false })
  }
  const leavePreview = (style: Style) => {
    setPreview(current => current?.style === style && !current.explicit ? undefined : current)
  }
  const togglePreview = (style: Style) => {
    setUnavailable(undefined)
    setPreview(current => current?.style === style && current.explicit ? undefined : { style, explicit: true })
  }
  return <details className="data-details style-previews"
    onToggle={event => { if (!event.currentTarget.open) setPreview(undefined) }}>
    <summary>Compare style previews</summary>
    <div className="style-preview-grid">
      {(Object.keys(styleLabels) as Style[]).map(style => {
        const path = `/style-previews/${style}`
        const active = preview?.style === style
        const pinned = active && preview.explicit
        const label = styleLabels[style]
        return <article className="style-preview-card" key={style}>
          <button type="button" className="style-preview-button" aria-label={`Preview ${label}`} aria-pressed={pinned}
            onPointerEnter={event => { if (event.pointerType === 'mouse') startPreview(style) }}
            onPointerLeave={() => leavePreview(style)}
            onFocus={() => startPreview(style)} onBlur={() => leavePreview(style)} onClick={() => togglePreview(style)}>
            {active && unavailable !== style
              ? <video key={style} ref={video} src={`${path}.mp4`} poster={`${path}.jpg`}
                muted playsInline loop preload="none" aria-hidden onError={() => setUnavailable(style)} />
              : <img src={`${path}.jpg`} width={480} height={320} alt="" loading="lazy" />}
            <span>{label}{pinned ? <Pause size={16} aria-hidden /> : <Play size={16} aria-hidden />}</span>
          </button>
          <p>{descriptions[style]}</p>
          {active && unavailable === style && <a href={`${path}.mp4`} target="_blank" rel="noreferrer">Open {label} clip</a>}
        </article>
      })}
    </div>
  </details>
}
