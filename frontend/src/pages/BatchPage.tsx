// Stage 4 (DECISIONS C56, Stage 2 design W2/W3): one daily file with three tabs.
// - Progress: how far each step is. It refreshes every 5 s only while something is waiting (C33: no hidden polling).
//   A step with nothing done is "waiting", never "clean": THADAM never reads an empty count as a safe result.
// - Complaints: what was found in each complaint, so "nothing found" and "AI unsure" can be looked at first.
// - Rows and set aside: the rows of the file as saved (the screen built for F05).
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { useQuery } from '@tanstack/react-query'
import type { TFunction } from 'i18next'
import { getBatch } from '../api'
import { unwrap } from '../api/query'
import { Link, navigate, setSearch, useLocation } from '../app/router'
import { href } from '../app/routes'
import {
  COMPLAINTS_PAGE, getComplaints, getProgress, SHOWS, type ComplaintRow, type Progress, type Show, type StageState,
} from '../complaints'
import { Badge, type Tone } from '../ui/Badge'
import { Button } from '../ui/Button'
import { DataTable, Pager, type Column } from '../ui/DataTable'
import { Message } from '../ui/Message'
import { ErrorState, LoadingState, QueryView } from '../ui/States'
import { tableOf } from './FileTable'
import { BatchView, POLL_MS } from './IntakePage'
import s from './Complaint.module.css'
import { WithInfo } from '../ui/Info'
import { TraceStep, TraceSteps, type TraceState } from '../ui/TraceSteps'

const TABS = ['progress', 'complaints', 'rows'] as const
type Tab = (typeof TABS)[number]
const n = (x: number) => x.toLocaleString('en-US')

export default function BatchPage({ id, onSessionEnded }: { id: number; onSessionEnded: () => void }) {
  const { t } = useTranslation()
  const { search } = useLocation()
  const tab: Tab = (TABS as readonly string[]).includes(search.get('tab') ?? '') ? search.get('tab') as Tab : 'progress'
  const batch = useQuery({ queryKey: ['batch', id], queryFn: () => unwrap(getBatch(id)) })

  return (
    <div className="intake">
      <p className="back"><Link to={tableOf(id)}>{t('files.back_one')}</Link></p>
      {batch.isError && <ErrorState error={batch.error} onRetry={() => void batch.refetch()} />}
      {batch.data && (
        <>
          <h1 className="wrap">{batch.data.file_name}</h1>
          <p className="what small">
            {t('ci.b.meta', { rows: n(batch.data.row_count), when: new Date(batch.data.uploaded_at).toLocaleString('en-IN'), by: batch.data.uploaded_by })}
            {batch.data.is_synthetic && <> · <Badge tone="neutral">{t('ci.synthetic')}</Badge></>}
          </p>
        </>
      )}
      <div className="tabs" role="group" aria-label={t('ci.b.tabs')}>
        {TABS.map((k) => (
          <button key={k} type="button" aria-pressed={tab === k}
            onClick={() => setSearch({ tab: k === 'progress' ? null : k, show: null, find: null, offset: null }, { push: true })}>
            {t(`ci.b.tab.${k}`)}
          </button>
        ))}
      </div>
      {tab === 'progress' && <ProgressTab id={id} />}
      {tab === 'complaints' && <ComplaintsTab id={id} />}
      {tab === 'rows' && <BatchView id={id} embedded onBack={() => navigate(href('complaints'))} onSessionEnded={onSessionEnded} />}
    </div>
  )
}

// ---------------------------------------------------------------- Progress

type Line = { key: string; tone: Tone; state: string; text: string }

function stageWord(st: StageState): [Tone, string] {
  if (st === 'done') return ['ok', 'done']
  if (st === 'failed' || st === 'dead') return ['bad', 'stopped']
  return ['wait', 'waiting']
}

function useLines() {
  const { t } = useTranslation()
  return (p: Progress): Line[] => {
    const st = p.steps
    const line = (key: string, tone: Tone, state: string, text: string): Line => ({ key, tone, state, text })
    const wait = (w: number, other: [Tone, string]): [Tone, string] => (w > 0 ? ['wait', 'waiting'] : other)
    const outcomes = Object.entries(st.visits.outcomes)
      .map(([k, v]) => `${t(`outcome.${k}`, { defaultValue: k })} ${n(v)}`).join(', ')
    return [
      line('rows', ...wait(st.rows.waiting, st.rows.error > 0 ? ['warn', 'look'] : ['ok', 'done']),
        t('ci.p.rows', { done: n(st.rows.done), total: n(st.rows.total), aside: n(st.rows.quarantined), err: n(st.rows.error) })),
      line('extracted', ...wait(st.extracted.waiting, ['ok', 'done']),
        t('ci.p.extracted', { done: n(st.extracted.done), total: n(st.extracted.total), none: n(st.extracted.nothing_found) })),
      line('roles', ...wait(st.roles.waiting, st.roles.needs_human > 0 ? ['warn', 'look'] : ['ok', 'done']),
        t('ci.p.roles', { done: n(st.roles.labelled), total: n(st.roles.total), unsure: n(st.roles.needs_human), notext: n(st.roles.no_text) })),
      line('compared', ...stageWord(st.compared.state), t('ci.p.compared', { n: n(st.compared.identifiers) })),
      st.visits.websites === 0
        ? line('visits', 'neutral', 'none', t('ci.p.no_sites'))
        : line('visits', ...wait(st.visits.waiting, st.visits.failed > 0 ? ['warn', 'look'] : ['ok', 'done']),
          t('ci.p.visits', { done: n(st.visits.done), total: n(st.visits.planned), wait: n(st.visits.waiting) }) +
          (st.visits.websites > st.visits.planned ? ` ${t('ci.p.covered', { n: n(st.visits.websites - st.visits.planned) })}` : '') +
          (outcomes ? ` ${t('ci.p.outcomes', { list: outcomes })}` : '')),
      st.lookups.domains === 0
        ? line('lookups', 'neutral', 'none', t('ci.p.no_domains'))
        : line('lookups', ...wait(st.lookups.waiting, st.lookups.failed > 0 ? ['warn', 'look'] : ['ok', 'done']),
          t('ci.p.lookups', { done: n(st.lookups.done), total: n(st.lookups.domains), failed: n(st.lookups.failed) })),
      st.scored.websites === 0
        ? line('scored', 'neutral', 'none', t('ci.p.no_sites'))
        : line('scored', ...wait(st.scored.waiting || (st.scored.websites - st.scored.done > 0 ? 1 : 0), ['ok', 'done']),
          t('ci.p.scored', { done: n(st.scored.done), total: n(st.scored.websites) })),
      st.suggestions.records === 0
        ? line('suggestions', 'neutral', 'none', t('ci.p.no_records'))
        : line('suggestions', ...wait(st.suggestions.waiting, ['ok', 'done']),
          t('ci.p.suggestions', { done: n(st.suggestions.done), total: n(st.suggestions.records), abstained: n(st.suggestions.abstained) }) +
          (st.suggestions.decided_first ? ` ${t('ci.p.decided_first', { n: n(st.suggestions.decided_first) })}` : '')),
    ]
  }
}

/** The dot of a step, from the same tone its word has. */
const DOT: Record<Tone, TraceState> = { ok: 'done', bad: 'stop', warn: 'look', medium: 'look', wait: 'wait', neutral: 'wait', unknown: 'unknown' }

function ProgressTab({ id }: { id: number }) {
  const { t } = useTranslation()
  const lines = useLines()
  const q = useQuery({
    queryKey: ['progress', id],
    queryFn: () => unwrap(getProgress(id)),
    staleTime: 0,
    refetchInterval: (query) => (query.state.data?.active ? POLL_MS : false),
  })
  return (
    <section className="box panel" aria-labelledby="prog-title">
      <WithInfo about={t('ci.p.title')} info={t('ci.p.note')}><h2 id="prog-title">{t('ci.p.title')}</h2></WithInfo>
      <div className="body">
        <QueryView query={q} lines={8}>
          {(p) => (
            <>
              <p className="small" role="status">{p.active ? t('ci.p.live') : t('ci.p.still')}</p>
              {p.network_mode === 'offline' && <Message tone="info">{t('ci.p.offline')}</Message>}
              <TraceSteps className={s.steps}>
                {lines(p).map((l) => (
                  <TraceStep key={l.key} state={DOT[l.tone]}><div className={s.step}>
                    <span className={s.stepName}>{t(`ci.p.step.${l.key}`)}</span>
                    <Badge tone={l.tone} family="status">{t(`ci.p.state.${l.state}`)}</Badge>
                    <span className={s.stepText}>{l.text}</span>
                  </div></TraceStep>
                ))}
              </TraceSteps>
            </>
          )}
        </QueryView>
      </div>
    </section>
  )
}

// ---------------------------------------------------------------- Complaints

const GROUPS: [string, string[]][] = [
  ['websites', ['url', 'domain']],
  ['money', ['upi_vpa', 'bank_account', 'ifsc', 'crypto_wallet', 'payment_link']],
  ['contacts', ['phone', 'whatsapp', 'email', 'social_profile_url', 'telegram_handle', 'instagram_handle', 'facebook_profile']],
]

function foundWords(types: Record<string, number>, t: TFunction): string {
  const parts = GROUPS.map(([g, ks]) => [g, ks.reduce((a, k) => a + (types[k] ?? 0), 0)] as const)
    .filter(([, v]) => v > 0).map(([g, v]) => t(`ci.found.${g}`, { count: v }))
  const known = new Set(GROUPS.flatMap(([, ks]) => ks))
  const other = Object.entries(types).filter(([k]) => !known.has(k)).reduce((a, [, v]) => a + v, 0)
  if (other > 0) parts.push(t('ci.found.other', { count: other }))
  return parts.join(' · ')
}

function ComplaintsTab({ id }: { id: number }) {
  const { t } = useTranslation()
  const { search } = useLocation()
  const show: Show = (SHOWS as readonly string[]).includes(search.get('show') ?? '') ? search.get('show') as Show : 'all'
  const find = search.get('find') ?? ''
  const offset = Math.max(0, Number(search.get('offset')) || 0)
  const [typed, setTyped] = useState(find)
  const q = useQuery({
    queryKey: ['batch-complaints', id, show, find, offset],
    queryFn: () => unwrap(getComplaints(id, show, find, offset)),
    placeholderData: (prev) => prev,
  })
  const go = (values: Record<string, string | number | null>) => setSearch({ tab: 'complaints', ...values })
  const submit = (e: FormEvent) => {
    e.preventDefault()
    go({ show: show === 'all' ? null : show, find: typed.trim() || null, offset: null })
  }
  const open = (r: ComplaintRow) => href('complaint', { id: r.revision_id }) + '?' + new URLSearchParams({
    batch: String(id), ...(show !== 'all' ? { show } : {}), ...(find ? { find } : {}), ...(offset ? { offset: String(offset) } : {}),
  })
  const aiWord = (r: ComplaintRow) => !r.extracted ? <Badge tone="wait" family="status">{t('ci.c.not_read')}</Badge>
    : r.role_pass === null ? <Badge tone="wait" family="status">{t('ci.c.ai_waiting')}</Badge>
      : r.role_pass === 'needs_human' ? <Badge tone="warn" family="status">{t('ci.c.ai_unsure')}</Badge>
        : r.role_pass === 'no_text' ? <Badge tone="neutral">{t('ci.c.no_text')}</Badge>
          : <Badge tone="ok" family="status">{t('ci.c.ai_done')}</Badge>
  const columns: Column<ComplaintRow>[] = [
    { key: 'row', header: t('ci.c.row'), align: 'end', cell: (r) => n(r.row_no) },
    { key: 'ack', header: t('ci.c.ack'), cell: (r) => <Link to={open(r)} className="mono">{r.ack_no}</Link> },
    {
      key: 'found', header: t('ci.c.found'),
      cell: (r) => !r.extracted ? <span className="small">{t('ci.c.not_read')}</span>
        : r.total === 0 ? <Badge tone="warn" family="status">{t('ci.c.nothing')}</Badge>
          : <span className="small">{foundWords(r.types, t)}</span>,
    },
    { key: 'ai', header: t('ci.c.ai'), cell: aiWord },
    { key: 'seen', header: t('ci.c.seen'), align: 'end', secondary: true, cell: (r) => (r.seen_before > 0 ? n(r.seen_before) : '–') },
    { key: 'kind', header: t('ci.c.kind'), secondary: true, cell: (r) => t(`ci.c.k.${r.kind}`) },
    { key: 'rev', header: t('ci.c.reviewed'), secondary: true, cell: (r) => (r.reviewed ? t('ci.c.yes') : '–') },
  ]
  return (
    <section aria-labelledby="cmp-title">
      <h2 id="cmp-title" className="sr-only">{t('ci.b.tab.complaints')}</h2>
      <div className="tabs sub" role="group" aria-label={t('ci.c.filters')}>
        {SHOWS.map((k) => (
          <button key={k} type="button" aria-pressed={show === k}
            onClick={() => go({ show: k === 'all' ? null : k, find: find || null, offset: null })}>
            {t(`ci.c.show.${k}`)}{q.data ? ` (${n(q.data.counts[k] ?? 0)})` : ''}
          </button>
        ))}
      </div>
      <form className={s.find} role="search" onSubmit={submit}>
        <label htmlFor="cmp-find">{t('ci.c.find')}</label>
        <input className="field" id="cmp-find" type="search" value={typed} maxLength={100} onChange={(e) => setTyped(e.target.value)} />
        <Button type="submit" size="sm">{t('ci.c.find_go')}</Button>
      </form>
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.isPending && <LoadingState lines={6} />}
      {q.data && (
        <>
          <DataTable caption={t('ci.c.caption')} columns={columns} rows={q.data.complaints}
            rowKey={(r) => String(r.revision_id)} busy={q.isFetching}
            empty={t(show === 'all' && !find ? 'ci.c.empty' : 'ci.c.empty_filter')} />
          <Pager offset={offset} limit={COMPLAINTS_PAGE} shown={q.data.complaints.length} total={q.data.counts[show] ?? null}
            onPage={(o) => go({ show: show === 'all' ? null : show, find: find || null, offset: o || null })} />
          <p className="small">{t('ci.c.help')}</p>
        </>
      )}
    </section>
  )
}
