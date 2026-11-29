import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { api } from '../lib/api'
import type { Dataset, Expectation } from '../lib/types'
import { Button, Notice, useToast } from './ui'

export const describeExpectation = (e: Pick<Expectation, 'x' | 'y' | 'direction'>) =>
  `${e.y} ${e.direction === 'increase' ? 'increases' : 'decreases'} as ${e.x} increases`

/** A prediction written down before results. LabMate gives no verdict on it. Nothing here is sent anywhere. */
export function ExpectationForm({ dataset }: { dataset: Dataset }) {
  const client = useQueryClient()
  const toast = useToast()
  const saved = dataset.meta.expectation
  const [x, setX] = useState(saved?.x ?? '')
  const [y, setY] = useState(saved?.y ?? '')
  const [direction, setDirection] = useState<string>(saved?.direction ?? '')
  const numeric = dataset.meta.columns.filter((c) => c.type === 'numeric').map((c) => c.name)
  const refresh = () => {
    client.invalidateQueries({ queryKey: ['datasets', dataset.project_id] })
    client.invalidateQueries({ queryKey: ['analyses', dataset.id] }) // an interpretation may now be out of date
  }
  const save = useMutation({
    mutationFn: () => api.setExpectation(dataset.id, { x, y, direction: direction as Expectation['direction'] }),
    onSuccess: () => { refresh(); toast('Expectation recorded') },
    onError: (error) => toast(error.message, 'error'),
  })
  const clear = useMutation({
    mutationFn: () => api.clearExpectation(dataset.id),
    onSuccess: () => { setX(''); setY(''); setDirection(''); refresh(); toast('Expectation cleared') },
    onError: (error) => toast(error.message, 'error'),
  })
  const complete = Boolean(x && y && direction && x !== y)
  const changed = !saved || saved.x !== x || saved.y !== y || saved.direction !== direction

  const columnSelect = (label: string, value: string, set: (value: string) => void) => (
    <label className="flex min-w-0 flex-col text-sm font-medium">
      {label}
      <select className="input mt-1" value={value} onChange={(e) => set(e.target.value)}>
        <option value="">Choose a column</option>
        {numeric.map((name) => <option key={name} value={name}>{name}</option>)}
      </select>
    </label>
  )

  return (
    <section className="panel p-4" aria-labelledby={`expectation-${dataset.id}`}>
      <h2 id={`expectation-${dataset.id}`} className="font-semibold">Expected direction</h2>
      <p className="text-sm text-muted">
        Write down what you predict, ideally before looking at results, so that you can compare it yourself later.
        LabMate gives no verdict on it: a single run of measurements cannot be judged this way, and there is no validated
        method here for repeated experiments.
      </p>
      <div className="mt-3 grid gap-3 sm:grid-cols-3">
        {columnSelect('As this increases (X)', x, setX)}
        {columnSelect('This measurement (Y)', y, setY)}
        <label className="flex min-w-0 flex-col text-sm font-medium">
          I expect Y to
          <select className="input mt-1" value={direction} onChange={(e) => setDirection(e.target.value)}>
            <option value="">Choose a direction</option>
            <option value="increase">increase</option>
            <option value="decrease">decrease</option>
          </select>
        </label>
      </div>
      {x !== '' && x === y && <p className="mt-2 text-sm text-warn">Choose two different columns.</p>}
      {saved && <p className="mt-3 text-sm"><strong>Recorded:</strong> {describeExpectation(saved)}.</p>}
      {saved?.recorded_after_results && (
        <div className="mt-2"><Notice>This was recorded after results for this dataset had been calculated.</Notice></div>
      )}
      <div className="mt-3 flex flex-wrap justify-end gap-2">
        {saved && <Button busy={clear.isPending} onClick={() => clear.mutate()}>Clear</Button>}
        <Button disabled={!complete || !changed} busy={save.isPending} onClick={() => save.mutate()}>Record expectation</Button>
      </div>
    </section>
  )
}
