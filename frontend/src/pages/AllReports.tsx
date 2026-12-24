// F30b (DECISIONS C69): "Generate all reports (N)": a separate PDF for every complaint the list's filters hold, together as one ZIP.
// The list's own answer says how far the newest batch is, so this part asks nothing while it waits.
import { useEffect, useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { Role } from '../api'
import { unwrap } from '../api/query'
import { askAllReports, cancelBatch, getBatches, saveZip, zipUrl, type ListFilter, type ReportBatch, type ReportChoice } from '../reports'
import { Button } from '../ui/Button'
import { Dialog } from '../ui/Dialog'
import { GlowButton, type GlowState } from '../ui/GlowButton'
import { Message } from '../ui/Message'
import { ErrorState, QueryView } from '../ui/States'
import { Choose, firstChoice, isOfficer, NAMES, reportTime } from './ReportBox'
import s from './Report.module.css'

const num = (x: number) => x.toLocaleString('en-IN')

/** `count`: complaints under the filter on every page. `batch`: this person's newest batch, as the server knows it. */
export default function AllReports({ filter, count, limit, batch, role }: {
  filter: ListFilter; count: number; limit: number; batch: ReportBatch | null; role: Role
}) {
  const { t, i18n } = useTranslation()
  const client = useQueryClient()
  const [open, setOpen] = useState(false)
  const [followed, follow] = useState<number | null>(null) // the batch this visit has seen running: only that one is offered when done
  const [choice, setChoice] = useState<ReportChoice>(() => firstChoice(i18n.language, false))
  const running = batch?.state === 'running' ? batch.id : null
  useEffect(() => { if (running !== null) follow(running) }, [running])
  const where = JSON.stringify(filter)
  useEffect(() => { follow((id) => (id === running ? id : null)) }, [where]) // eslint-disable-line -- another list: the finished batch is not about it
  const reload = () => void client.invalidateQueries({ queryKey: ['complaints'] })
  const ask = useMutation({ mutationFn: () => unwrap(askAllReports(filter, count, choice)), onSuccess: (b) => follow(b.id), onSettled: reload })
  const stop = useMutation({ mutationFn: () => unwrap(cancelBatch(batch!.id)), onSettled: reload })

  const mine = batch && batch.id === followed ? batch : null
  const done = mine ? mine.ready + mine.failed : 0
  const state: GlowState = ask.isPending || mine?.state === 'running' ? 'busy' : mine?.state === 'done' ? (mine.ready ? 'ready' : 'error') : 'idle'
  const label = state === 'busy' ? (mine ? t('creport.all.btn.busy', { done: num(done), n: num(mine.total) }) : t('creport.btn.busy'))
    : t(`creport.all.btn.${state}`, { n: num(count) })
  const press = () => {
    if (!open && !mine) setChoice(firstChoice(i18n.language, false)) // the complaint text is off every time
    if (state === 'ready') saveZip(mine!.id)
    setOpen(true)
  }
  if (count === 0 && !mine) return null

  let body: ReactNode
  if (mine?.state === 'running') {
    body = (
      <>
        <p role="status" className={s.count}>{t('creport.all.of', { done: num(done), n: num(mine.total) })}</p>
        <progress className={s.progress} max={mine.total} value={done} aria-label={t('creport.all.progress')} />
        <Failures batch={mine} />
        <p className="small">{t('creport.all.leave')}</p>
        <div className={s.acts}><Button busy={stop.isPending} onClick={() => stop.mutate()}>{t('creport.cancel')}</Button></div>
      </>
    )
  } else if (mine) {
    body = (
      <>
        <Message tone={mine.state === 'done' && !mine.failed ? 'success' : 'warning'}>
          {mine.state === 'cancelled' ? t('creport.all.cancelled', { ready: num(mine.ready), n: num(mine.cancelled) })
            : t('creport.all.done', { ready: num(mine.ready), n: num(mine.total) })}
        </Message>
        <Failures batch={mine} />
        {mine.can_download && <p className="small">{t('creport.all.inside')}</p>}
        <div className={s.acts}>
          {mine.can_download && <a className={`file ${s.main}`} href={zipUrl(mine.id)} download>{t('creport.all.zip')}</a>}
          <Button kind="text" onClick={() => { follow(null); ask.reset() }}>{t('creport.all.again')}</Button>
        </div>
      </>
    )
  } else if (count > limit) body = <Message tone="warning">{t('creport.all.too_many', { max: num(limit), n: num(count) })}</Message>
  else {
    body = (
      <>
        <p>{t('creport.all.creates', { n: num(count) })}</p>
        <Choose officer={isOfficer(role)} canText={isOfficer(role)} choice={choice} onChoice={setChoice} starting={ask.isPending}
          onStart={() => ask.mutate()} many={num(count)} />
      </>
    )
  }
  return (
    <>
      <GlowButton state={state} onClick={press} label={label} say={state === 'idle' ? '' : t(`creport.all.say.${state}`)} />
      {open && (
        <Dialog title={t('creport.all.title')} onClose={() => { setOpen(false); ask.reset() }}>
          {ask.isError && !mine && <ErrorState error={ask.error} />}
          {body}
          <Recent mark={`${batch?.id}-${batch?.state}`} except={mine?.id} />
        </Dialog>
      )}
    </>
  )
}

function Failures({ batch }: { batch: ReportBatch }) {
  const { t } = useTranslation()
  if (!batch.failures.length) return null
  return (
    <section className={s.fails} aria-labelledby="all-failed">
      <h3 id="all-failed">{t('creport.all.failed', { n: num(batch.failures.length) })}</h3>
      <ul>
        {batch.failures.map((f) => <li key={f.ack_no}>{f.ack_no}: {t(`creport.err.${f.error}`, { defaultValue: t('creport.err.convert_failed') })}</li>)}
      </ul>
    </section>
  )
}

/** `except`: the batch the dialog shows already. */
function Recent({ mark, except }: { mark: string; except?: number }) {
  const { t } = useTranslation()
  const q = useQuery({ queryKey: ['report-batches', 'mine', mark], queryFn: () => unwrap(getBatches(4, true)), staleTime: 0 })
  return (
    <section className={s.earlier} aria-labelledby="all-earlier">
      <h3 id="all-earlier">{t('creport.all.earlier')}</h3>
      <QueryView query={q} lines={1} isEmpty={(x) => !x.batches.some((b) => over(b) && b.id !== except)} empty={<p className="small">{t('creport.all.none')}</p>}>
        {(x) => <BatchList batches={x.batches.filter((b) => b.id !== except)} />}
      </QueryView>
    </section>
  )
}

/** Finished or cancelled, with at least one report in it. */
export const over = (b: ReportBatch) => b.state !== 'running' && b.ready > 0

export function BatchList({ batches }: { batches: ReportBatch[] }) {
  const { t } = useTranslation()
  return (
    <ul className={s.list}>
      {batches.filter(over).map((b) => (
        <li key={b.id}>
          <span>{t('creport.all.line', { ready: num(b.ready), n: num(b.total) })}<br />
            {reportTime(b.created_at)} · {b.created_by}{b.options.language ? ` · ${NAMES[b.options.language]}` : ''}</span>
          {b.can_download ? <a className="file" href={zipUrl(b.id)} download aria-label={`${t('creport.all.zip')}: ${b.ref_no}`}>ZIP</a>
            : <span className="small">{t('creport.officers')}</span>}
        </li>
      ))}
    </ul>
  )
}
