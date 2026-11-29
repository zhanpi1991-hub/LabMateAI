import type { Provenance } from '../lib/types'
import { cx, Notice } from './ui'

/**
 * LabMate's origin markers. Content says where it came from,
 * using shape and text as well as colour.
 */
export const ORIGINS = {
  observed: { label: 'Observed data', help: 'Values exactly as they appear in your uploaded file.', mark: 'rounded-full bg-text', box: 'border-line bg-surface text-text' },
  calculated: { label: 'Calculated', help: 'Computed from your data with pandas, NumPy and SciPy. No AI involved.', mark: 'bg-cyan', box: 'border-cyan/30 bg-cyan-soft text-cyan' },
  ai: { label: 'AI interpretation', help: 'Written by a language model. It can be wrong, so check it.', mark: 'rotate-45 bg-ai', box: 'border-ai/30 bg-ai-soft text-ai' },
  offline: { label: 'Offline fallback', help: 'Produced by fixed rules or templates. Not written by a language model.', mark: 'rounded-full border-2 border-warn', box: 'border-warn/30 bg-warn-soft text-warn' },
  hypothesis: { label: 'Hypothesis', help: 'A prediction to be tested, not a finding.', mark: 'rounded-full border-2 border-muted', box: 'border-dashed border-muted/50 bg-surface text-muted' },
  limitation: { label: 'Limits and uncertainty', help: 'What these results cannot tell you.', mark: 'rotate-45 border-2 border-muted', box: 'border-line bg-subtle text-muted' },
} as const

export type Origin = keyof typeof ORIGINS

export function OriginTag({ origin, label }: { origin: Origin; label?: string }) {
  const info = ORIGINS[origin]
  return (
    <span title={info.help} className={cx('inline-flex shrink-0 items-center gap-1.5 rounded border px-1.5 py-0.5 font-sans text-xs font-medium tracking-normal', info.box)}>
      <span aria-hidden className={cx('size-2', info.mark)} />
      {label ?? info.label}
    </span>
  )
}

export const originOf = (provenance: Provenance): Origin => (provenance.source === 'live_llm' ? 'ai' : 'offline')

export function ProvenanceNotice({ provenance }: { provenance: Provenance }) {
  const origin = originOf(provenance)
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <OriginTag origin={origin} label={origin === 'ai' ? `AI-generated (${provenance.model ?? 'model not reported'})`
          : provenance.source === 'unknown' ? 'Saved text withheld' : undefined} />
        {provenance.edited && <span className="text-xs text-muted">Edited by you</span>}
      </div>
      <p className="text-sm text-muted">{provenance.notice}</p>
      {provenance.warnings.length > 0 && (
        <Notice>
          <p className="font-semibold">Integrity checks flagged this output</p>
          <ul className="mt-1 list-disc space-y-1 pl-4">
            {provenance.warnings.map((w) => <li key={w}>{w}</li>)}
          </ul>
        </Notice>
      )}
    </div>
  )
}
