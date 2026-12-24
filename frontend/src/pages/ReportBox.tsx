// F30 (DECISIONS C68): the "Generate report" button of one complaint and its dialog: choose, wait, download.
// The server decides what a role may put in; the dialog only says it beforehand. The report keeps being made when the
// dialog is closed, and the button then shows how far it is.
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { Role } from '../api'
import { unwrap } from '../api/query'
import {
  askReport, cancelReport, getReport, getReportsOf, isOpen, pdfUrl, savePdf, showPdf, type Report, type ReportChoice, type ReportLanguage,
} from '../reports'
import { Button } from '../ui/Button'
import { Dialog } from '../ui/Dialog'
import { GlowButton, type GlowState } from '../ui/GlowButton'
import { Hash, shortHash } from '../ui/Hash'
import { Message } from '../ui/Message'
import { ErrorState, LoadingState, QueryView } from '../ui/States'
import s from './Report.module.css'

export const REPORT_POLL_MS = 1500
const NAMES: Record<ReportLanguage, string> = { en: 'English', ta: 'தமிழ்' }
/** Indian time, whatever the browser is set to: the PDF and its file name use it too. */
export const reportTime = (iso: string) => new Date(iso).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Kolkata' })

/** `revision` must also be the React key: another complaint starts again with "Generate report". */
export default function ReportBox({ revision, role, hasText }: { revision: number; role: Role; hasText: boolean }) {
  const { i18n } = useTranslation()
  const officer = role === 'analyst' || role === 'reviewer'
  const [open, setOpen] = useState(false)
  const [id, setId] = useState<number | null>(null)
  const [choice, setChoice] = useState<ReportChoice>({
    language: i18n.language === 'ta' ? 'ta' : 'en', include_narrative: officer && hasText, include_screenshots: true, full_links: false,
  })
  const client = useQueryClient()
  const job = useQuery({
    queryKey: ['report', id], queryFn: () => unwrap(getReport(id!)), enabled: id !== null, staleTime: 0,
    refetchInterval: (q) => (q.state.data && isOpen(q.state.data.state) ? REPORT_POLL_MS : false), refetchIntervalInBackground: true,
  })
  const ask = useMutation({
    mutationFn: () => unwrap(askReport(revision, choice)),
    onSuccess: (r) => { client.setQueryData(['report', r.id], r); setId(r.id) },
  })
  const report = id === null ? null : job.data ?? null
  const ended = report && !isOpen(report.state) ? report.id : null
  useEffect(() => { if (ended !== null) void client.invalidateQueries({ queryKey: ['reports'] }) }, [ended, client])

  const again = () => { setId(null); ask.reset() }
  const state: GlowState = ask.isPending || (report && isOpen(report.state)) ? 'busy'
    : report?.state === 'ready' ? 'ready' : report?.state === 'failed' || (ask.isError && !open) ? 'error' : 'idle'
  const press = () => {
    if (!i18n.language.startsWith(choice.language) && id === null && !open) setChoice((c) => ({ ...c, language: i18n.language === 'ta' ? 'ta' : 'en' }))
    if (state === 'ready') savePdf(report!.id) // the label says Download; the dialog offers the rest
    setOpen(true)
  }
  return (
    <>
      <GlowButton state={state} onClick={press} />
      {open && (
        <ReportDialog revision={revision} officer={officer} hasText={hasText} choice={choice} onChoice={setChoice} report={report}
          starting={ask.isPending} failed={ask.error ?? (id !== null && job.isError ? job.error : null)} onStart={() => ask.mutate()}
          onRecheck={() => (ask.isError ? ask.mutate() : void job.refetch())} onAgain={again} onFound={setId} onClose={() => setOpen(false)} />
      )}
    </>
  )
}

function ReportDialog(p: {
  revision: number; officer: boolean; hasText: boolean; choice: ReportChoice; onChoice: (c: ReportChoice) => void; report: Report | null
  starting: boolean; failed: unknown; onStart: () => void; onRecheck: () => void; onAgain: () => void; onFound: (id: number) => void; onClose: () => void
}) {
  const { t } = useTranslation()
  const { report, onFound } = p
  const earlier = useQuery({ queryKey: ['reports', p.revision], queryFn: () => unwrap(getReportsOf(p.revision)) })
  // a report of mine that is still being made (started before the page was reloaded) is picked up again
  const running = report ? undefined : earlier.data?.reports.find((r) => r.mine && r.revision_id === p.revision && isOpen(r.state))?.id
  useEffect(() => { if (running !== undefined) onFound(running) }, [running, onFound])

  let body
  if (report && isOpen(report.state)) body = <Working report={report} />
  else if (report?.state === 'ready') body = <Ready report={report} onAgain={p.onAgain} />
  else if (report?.state === 'failed') {
    body = (
      <>
        <Message tone="error">{t(`creport.err.${report.error}`, { defaultValue: t('creport.err.convert_failed') })}</Message>
        <div className={s.acts}>
          <Button kind="primary" busy={p.starting} onClick={p.onStart}>{t('creport.retry')}</Button>
          <Button kind="text" onClick={p.onAgain}>{t('creport.change')}</Button>
        </div>
      </>
    )
  } else body = <Choose {...p} />
  return (
    <Dialog title={t('creport.title')} onClose={p.onClose}>
      {p.failed ? <ErrorState error={p.failed} onRetry={p.onRecheck} /> : null}
      {body}
      <section className={s.earlier} aria-labelledby="rep-earlier">
        <h3 id="rep-earlier">{t('creport.earlier')}</h3>
        <QueryView query={earlier} lines={1} isEmpty={(x) => !x.reports.some((r) => r.state === 'ready')} empty={<p className="small">{t('creport.none')}</p>}>
          {(x) => <ReportList reports={x.reports.filter((r) => r.state === 'ready')} />}
        </QueryView>
      </section>
    </Dialog>
  )
}

function Choose({ officer, hasText, choice, onChoice, starting, onStart }: Parameters<typeof ReportDialog>[0]) {
  const { t } = useTranslation()
  const set = (part: Partial<ReportChoice>) => onChoice({ ...choice, ...part })
  const canText = officer && hasText
  const tick = (key: 'include_narrative' | 'include_screenshots' | 'full_links', name: string, note: string, can = true) => (
    <div className={s.opt}>
      <input type="checkbox" id={`rep-${name}`} checked={can && choice[key]} disabled={!can} aria-describedby={`rep-${name}-n`}
        onChange={(e) => set({ [key]: e.target.checked })} />
      <div>
        <label htmlFor={`rep-${name}`}>{t(`creport.${name}`)}</label>
        <p id={`rep-${name}-n`} className="small">{note}</p>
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
      {tick('include_narrative', 'text', t(!officer ? 'creport.text_no' : hasText ? 'creport.text_n' : 'creport.text_none'), canText)}
      {tick('include_screenshots', 'pictures', t('creport.pictures_n'))}
      {tick('full_links', 'links', t('creport.links_n'))}
      <div className={s.acts}><Button kind="primary" type="submit" busy={starting}>{t('creport.make')}</Button></div>
    </form>
  )
}

function Working({ report }: { report: Report }) {
  const { t } = useTranslation()
  const client = useQueryClient()
  const stop = useMutation({ mutationFn: () => unwrap(cancelReport(report.id)), onSuccess: (r) => client.setQueryData(['report', r.id], r),
    onError: () => void client.invalidateQueries({ queryKey: ['report', report.id] }) })
  return (
    <>
      <p role="status">{t(`creport.now.${report.state}`)}</p>
      <LoadingState lines={2} label={t('creport.btn.busy')} />
      <p className="small">{t('creport.leave')}</p>
      <div className={s.acts}><Button busy={stop.isPending} onClick={() => stop.mutate()}>{t('creport.cancel')}</Button></div>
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
