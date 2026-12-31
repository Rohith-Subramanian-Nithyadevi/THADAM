// F30, F30b (DECISIONS C68, C69): the report button of one complaint in the list, and its dialog: choose, wait, download.
// The state comes from the list the server sends (this person's newest report of the latest version), so it survives a reload and
// paging, and the page asks one question for all rows. The server decides what a role may put in; the dialog only says it beforehand.
import { useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { Role } from '../api'
import { unwrap } from '../api/query'
import {
  askReport, cancelReport, getReport, getReportsOf, isOpen, pdfUrl, savePdf, showPdf, type LatestReport, type Report, type ReportChoice, type ReportLanguage,
} from '../reports'
import { Button } from '../ui/Button'
import { Dialog } from '../ui/Dialog'
import { GlowButton, type GlowState } from '../ui/GlowButton'
import { Hash, shortHash } from '../ui/Hash'
import { Message } from '../ui/Message'
import { ErrorState, LoadingState, QueryView } from '../ui/States'
import s from './Report.module.css'

export const NAMES: Record<ReportLanguage, string> = { en: 'English', ta: 'தமிழ்' }
/** Indian time, whatever the browser is set to: the PDF and its file name use it too. */
export const reportTime = (iso: string) => new Date(iso).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata' })
export const isOfficer = (role: Role) => role === 'analyst' || role === 'reviewer'
export const firstChoice = (language: string, text: boolean): ReportChoice =>
  ({ language: language === 'ta' ? 'ta' : 'en', include_narrative: text, include_screenshots: true, full_links: false })

export default function ReportBox({ revision, ack, role, hasText, latest }: {
  revision: number; ack: string; role: Role; hasText: boolean; latest: LatestReport | null
}) {
  const { t, i18n } = useTranslation()
  const text = isOfficer(role) && hasText
  const client = useQueryClient()
  const [open, setOpen] = useState(false)
  const [again, setAgain] = useState(false)                       // "Make another report": the choices, although one is ready
  const [asked, setAsked] = useState<LatestReport | null>(null)   // asked for in this visit; counts until the list knows it
  const [choice, setChoice] = useState<ReportChoice>(() => firstChoice(i18n.language, text))
  const now = asked && isOpen(asked.state) && (!latest || latest.id < asked.id) ? asked : latest
  const job = useQuery({
    queryKey: ['report', now?.id, now?.state], queryFn: () => unwrap(getReport(now!.id)), enabled: open && now !== null && !again, staleTime: 0,
    placeholderData: (prev) => (prev?.id === now?.id ? prev : undefined),
  })
  const reload = () => void client.invalidateQueries({ queryKey: ['complaints'] })
  const ask = useMutation({
    mutationFn: (c: ReportChoice) => unwrap(askReport(revision, c)),
    onSuccess: (r) => { client.setQueryData(['report', r.id, r.state], r); setAsked(r); setAgain(false); reload() },
  })
  const stop = useMutation({ mutationFn: () => unwrap(cancelReport(now!.id)), onSuccess: () => setAsked(null), onSettled: reload })

  const state: GlowState = ask.isPending || (now && isOpen(now.state)) ? 'busy'
    : now?.state === 'ready' ? 'ready' : now?.state === 'failed' || (ask.isError && !open) ? 'error' : 'idle'
  const words = state === 'busy' && now?.state === 'queued' ? 'queued' : state
  const press = () => {
    if (!open && now === null) setChoice(firstChoice(i18n.language, text))
    if (state === 'ready') savePdf(now!.id) // the label says Download; the dialog offers the rest
    setOpen(true)
  }
  const report = now && !again ? job.data ?? null : null
  const failed = ask.error ?? (now && !again && job.isError ? job.error : null)

  let body: ReactNode
  if (!now || again) body = <Choose officer={isOfficer(role)} canText={text} choice={choice} onChoice={setChoice} starting={ask.isPending} onStart={() => ask.mutate(choice)} />
  else if (isOpen(now.state)) body = <Working state={now.state} stopping={stop.isPending} onStop={() => stop.mutate()} />
  // the list may know it is finished while `report` is still the earlier answer (placeholderData): wait, it has not failed
  else if (!report || isOpen(report.state)) body = job.isError ? null : <LoadingState lines={2} />
  else if (report.state === 'ready') body = <Ready report={report} onAgain={() => setAgain(true)} />
  else {
    const same = { ...firstChoice(report.language, false), ...report.options }
    body = (
      <>
        <Message tone="error">{t(`creport.err.${report.error}`, { defaultValue: t('creport.err.convert_failed') })}</Message>
        <div className={s.acts}>
          <Button kind="primary" busy={ask.isPending} onClick={() => ask.mutate(same)}>{t('creport.retry')}</Button>
          <Button kind="text" onClick={() => { setChoice(same); setAgain(true) }}>{t('creport.change')}</Button>
        </div>
      </>
    )
  }
  return (
    <>
      {/* read out only what was asked for here: after "Generate all reports" 25 rows would speak at once */}
      <GlowButton variant="quiet" size="compact" state={state} waiting={words === 'queued'} onClick={press} label={t(`creport.row.${words}`)} name={t(`creport.name.${words}`, { id: ack })}
        say={asked && now?.id === asked.id && state !== 'idle' ? undefined : ''} />
      {open && (
        <Dialog title={t('creport.title')} onClose={() => { setOpen(false); setAgain(false) }}>
          <p className="small">{ack}</p>
          {failed ? <ErrorState error={failed} onRetry={() => (ask.isError ? ask.mutate(choice) : void job.refetch())} /> : null}
          {body}
          <Earlier revision={revision} mark={`${now?.id}-${now?.state}`} />
        </Dialog>
      )}
    </>
  )
}

function Earlier({ revision, mark }: { revision: number; mark: string }) {
  const { t } = useTranslation()
  const earlier = useQuery({ queryKey: ['reports', revision, mark], queryFn: () => unwrap(getReportsOf(revision)), staleTime: 0 })
  return (
    <section className={s.earlier} aria-labelledby="rep-earlier">
      <h3 id="rep-earlier">{t('creport.earlier')}</h3>
      <QueryView query={earlier} lines={1} isEmpty={(x) => !x.reports.some((r) => r.state === 'ready')} empty={<p className="small">{t('creport.none')}</p>}>
        {(x) => <ReportList reports={x.reports.filter((r) => r.state === 'ready')} />}
      </QueryView>
    </section>
  )
}

/** The choices of one report, or of `many` (then the complaint text is said to be opened for every one of them). */
export function Choose({ officer, canText, choice, onChoice, starting, onStart, many }: {
  officer: boolean; canText: boolean; choice: ReportChoice; onChoice: (c: ReportChoice) => void; starting: boolean; onStart: () => void; many?: string
}) {
  const { t } = useTranslation()
  const set = (part: Partial<ReportChoice>) => onChoice({ ...choice, ...part })
  const tick = (key: 'include_narrative' | 'include_screenshots' | 'full_links', name: string, note: string, can = true, strong = false) => (
    <div className={s.opt}>
      <input type="checkbox" id={`rep-${name}`} checked={can && choice[key]} disabled={!can} aria-describedby={`rep-${name}-n`}
        onChange={(e) => set({ [key]: e.target.checked })} />
      <div>
        <label htmlFor={`rep-${name}`}>{t(`creport.${name}`)}</label>
        <p id={`rep-${name}-n`} className={strong ? s.strong : 'small'}>{note}</p>
      </div>
    </div>
  )
  return (
    <form onSubmit={(e) => { e.preventDefault(); if (!starting) onStart() }}>
      <fieldset className={s.lang}>
        <legend>{t('creport.language')}</legend>
        {(['en', 'ta'] as const).map((x) => (
          <label key={x} lang={x}>
            <input type="radio" name="rep-lang" value={x} checked={choice.language === x} onChange={() => set({ language: x })} /> {NAMES[x]}
          </label>
        ))}
      </fieldset>
      {tick('include_narrative', 'text', !officer ? t('creport.text_no') : many ? t('creport.all.text_n', { n: many }) : t(canText ? 'creport.text_n' : 'creport.text_none'),
        canText, officer && !!many)}
      {tick('include_screenshots', 'pictures', t('creport.pictures_n'))}
      {tick('full_links', 'links', t('creport.links_n'))}
      <div className={s.acts}><Button kind="primary" type="submit" busy={starting}>{many ? t('creport.all.make', { n: many }) : t('creport.make')}</Button></div>
    </form>
  )
}

function Working({ state, stopping, onStop }: { state: string; stopping: boolean; onStop: () => void }) {
  const { t } = useTranslation()
  return (
    <>
      <p role="status">{t(`creport.now.${state}`)}</p>
      <LoadingState lines={2} label={t('creport.btn.busy')} />
      <p className="small">{t('creport.leave')}</p>
      <div className={s.acts}><Button busy={stopping} onClick={onStop}>{t('creport.cancel')}</Button></div>
    </>
  )
}

function Ready({ report, onAgain }: { report: Report; onAgain: () => void }) {
  const { t } = useTranslation()
  const show = useMutation({ mutationFn: () => showPdf(report.id) })
  return (
    <>
      <Message tone="success">{t('creport.done', { ref: report.ref_no })}</Message>
      {report.warnings.map((w) => <Message key={w} tone="warning">{t(`creport.warn.${w}`, { defaultValue: w })}</Message>)}
      <p className={s.facts}>
        <span>{fileSize(report.pdf_size!)}{report.pages ? ` · ${t('creport.pages', { n: report.pages })}` : ''}</span>
        <Hash value={report.pdf_sha256!} />
      </p>
      <div className={s.acts}>
        <a className={`file ${s.main}`} href={pdfUrl(report.id)} download>{t('creport.download')}</a>
        <Button busy={show.isPending} onClick={() => show.mutate()}>{t('creport.tab')}</Button>
        <Button kind="text" onClick={onAgain}>{t('creport.another')}</Button>
      </div>
      {show.data === false && <Message tone="error">{t('creport.tab_failed')}</Message>}
    </>
  )
}

export const fileSize = (bytes: number) =>
  bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`

/** Finished reports, newest first. `named` also names the complaint (the Reports screen). */
export function ReportList({ reports, named }: { reports: Report[]; named?: (r: Report) => React.ReactNode }) {
  const { t } = useTranslation()
  return (
    <ul className={s.list}>
      {reports.map((r) => (
        <li key={r.id}>
          <span>
            {named && <>{named(r)}<br /></>}
            {reportTime(r.created_at)} · {r.created_by} · {NAMES[r.language]}{' '}
            <code className="small" title={r.pdf_sha256 ?? undefined}>{shortHash(r.pdf_sha256 ?? '')}</code>
          </span>
          {r.can_download
            ? <a className="file" href={pdfUrl(r.id)} download aria-label={`${t('creport.download')}: ${r.ref_no}`}>PDF</a>
            : <span className="small">{t('creport.officers')}</span>}
        </li>
      ))}
    </ul>
  )
}
