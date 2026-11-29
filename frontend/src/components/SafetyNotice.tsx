import type { ReportSafety } from '../lib/types'
import { AUTHOR_LABEL, AUTHOR_NOTES_HEADING, EMERGENCY, SAFETY_NOTICES } from '../lib/safety'

export function TitledList({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null
  return (
    <div>
      <p className="font-medium">{title}</p>
      <ul className="mt-1 list-disc space-y-1 break-words pl-5">{items.map((item, i) => <li key={i}>{item}</li>)}</ul>
    </div>
  )
}

/** The fixed safety wording. Shown wherever practical work could be planned or written up. */
export function SafetyNotice() {
  return (
    <section aria-label="Safety information" className="rounded-[10px] border-l-4 border-warn bg-warn-soft p-4 text-sm">
      <ul className="list-disc space-y-1 pl-5">{SAFETY_NOTICES.map((line) => <li key={line}>{line}</li>)}</ul>
      <p className="mt-2 font-semibold">{EMERGENCY}</p>
    </section>
  )
}

/** A report's safety information, worked out by the server. It is not an editable section, and it prints.
 *  LabMate's fixed statements and what the author typed are two separate regions. */
export function ReportSafetyBlock({ safety }: { safety: ReportSafety }) {
  return (
    <>
      <section aria-label="Safety information" className="mt-5 space-y-3 rounded-[10px] border-2 border-warn p-4 text-sm">
        <h2 className="text-lg font-semibold text-heading">Safety information (added by LabMate)</h2>
        {safety.warning && <p className="font-semibold">{safety.warning}</p>}
        <ul className="list-disc space-y-1 pl-5 font-medium">
          {[...safety.notices, safety.emergency].map((line) => <li key={line}>{line}</li>)}
        </ul>
        <p className="font-semibold">{safety.review_status}</p>
        <TitledList title="Questions that a qualified adult must consider" items={safety.required_review_questions} />
        <p>{safety.concerns_caveat}</p>
      </section>
      <section aria-label="Unchecked author notes" className="mt-4 space-y-3 border-l-4 border-line-strong pl-3 text-sm [overflow-wrap:anywhere]">
        <h2 className="text-lg font-semibold text-heading">{AUTHOR_NOTES_HEADING}</h2>
        <p className="font-semibold text-muted">{AUTHOR_LABEL}</p>
        {safety.worksheets.length === 0 && <p>No worksheet notes are recorded.</p>}
      {safety.worksheets.map((entry, index) => (
        <div key={index} className="space-y-2 border-t border-line pt-2">
          <p className="break-words font-semibold">Worksheet: {entry.topic}</p>
          <TitledList title="Safety concerns recorded" items={entry.safety_concerns} />
          <TitledList title="Known limitations recorded" items={entry.known_limitations} />
          <TitledList title="Safety notes saved with an earlier plan" items={entry.saved_safety_notes} />
          <TitledList title="Error sources saved with an earlier plan" items={entry.saved_error_sources} />
          {entry.withheld_sections.length > 0 && <p>Withheld from an earlier plan: {entry.withheld_sections.join(', ')}.</p>}
          {entry.read_by_author && <p>A read mark means only that the author says they read it. It is not a review or an approval.</p>}
        </div>
      ))}
      </section>
    </>
  )
}
