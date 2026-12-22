// Stage 7 (Stage 2 design S19; DECISIONS C59): the lists THADAM works from, read only (B9). Lists from the PS are named
// so; lists THADAM made up until the Wing gives the official one are marked PLACEHOLDER on screen. Nothing is edited
// here (the 21 website types are fixed by the PS; the fraud-type list waits for the Wing, B12).
import type { ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { useQuery } from '@tanstack/react-query'
import { unwrap } from '../api/query'
import { getReference, type Reference } from '../today'
import { Badge } from '../ui/Badge'
import { DataTable, type Column } from '../ui/DataTable'
import { QueryView } from '../ui/States'
import s from './Today.module.css'

const PLACEHOLDER = 'PLACEHOLDER - NOT THE OFFICIAL SCHEMA'
const SECTIONS = ['types', 'fraud', 'payment', 'links', 'status', 'visits', 'changes', 'brands'] as const

function Section({ id, title, source, children }: { id: string; title: string; source: ReactNode; children: ReactNode }) {
  return (
    <section className={`${s.card} ${s.section}`} aria-labelledby={`ref-${id}`} id={`s-${id}`}>
      <h2 id={`ref-${id}`} className={s.cardTitle}>{title}</h2>
      <p className="small">{source}</p>
      {children}
    </section>
  )
}

export default function ReferencePage() {
  const { t, i18n } = useTranslation()
  const ta = i18n.language === 'ta'
  const ref = useQuery({ queryKey: ['reference'], queryFn: () => unwrap(getReference()) })
  const ps = t('reference.from_ps')
  const ph = <span className={s.placeholder}>{PLACEHOLDER}</span>
  const yes = (b: boolean) => (b ? t('reference.yes') : t('reference.no'))
  return (
    <div className={s.page}>
      <h1>{t('reference.title')}</h1>
      <p className="what">{t('reference.what')}</p>
      <nav aria-label={t('reference.contents')}>
        <ul className={s.toc}>{SECTIONS.map((k) => <li key={k}><a href={`#s-${k}`}>{t(`reference.s.${k}`)}</a></li>)}</ul>
      </nav>
      <QueryView query={ref} lines={8}>
        {(r: Reference) => {
          const cats = new Map(r.fraud_categories.map((c) => [c.code, ta ? c.label_ta : c.label]))
          const typeCols: Column<Reference['website_types'][number]>[] = [
            { key: 'n', header: '#', cell: (_x) => r.website_types.indexOf(_x) + 1, align: 'end' },
            { key: 'ps', header: t('reference.col.ps_words'), cell: (x) => x.label_ps },
            { key: 'ta', header: t('reference.col.tamil'), cell: (x) => <span lang="ta">{x.label_ta}</span> },
            { key: 'code', header: t('reference.col.code'), cell: (x) => <span className="mono">{x.code}</span>, secondary: true },
            { key: 'on', header: t('reference.col.in_use'), cell: (x) => yes(x.active) },
          ]
          return (
            <>
              <Section id="types" title={t('reference.s.types')} source={<>{ps} (k). {t('reference.tamil_draft')}</>}>
                <DataTable caption={t('reference.s.types')} columns={typeCols} rows={r.website_types} rowKey={(x) => x.code} />
              </Section>
              <Section id="fraud" title={t('reference.s.fraud')} source={<>{ph}. {t('reference.fraud_src')}</>}>
                <DataTable caption={t('reference.s.fraud')} rows={r.fraud_types} rowKey={(x) => x.code} columns={[
                  { key: 'cat', header: t('reference.col.category'), cell: (x) => (x.category ? cats.get(x.category) ?? x.category : '-') },
                  { key: 'label', header: t('reference.col.name'), cell: (x) => (ta ? <span lang="ta">{x.label_ta}</span> : x.label) },
                  { key: 'code', header: t('reference.col.code'), cell: (x) => <span className="mono">{x.code}</span>, secondary: true },
                  { key: 'on', header: t('reference.col.in_use'), cell: (x) => yes(x.active) },
                ]} />
              </Section>
              <Section id="payment" title={t('reference.s.payment')} source={<>{ps} (g). {t('reference.tamil_draft')}</>}>
                <DataTable caption={t('reference.s.payment')} rows={r.payment_modes} rowKey={(x) => x.code} columns={[
                  { key: 'ps', header: t('reference.col.ps_words'), cell: (x) => x.label_ps },
                  { key: 'ta', header: t('reference.col.tamil'), cell: (x) => <span lang="ta">{x.label_ta}</span> },
                ]} />
              </Section>
              <Section id="links" title={t('reference.s.links')} source={t('reference.links_src')}>
                <DataTable caption={t('reference.s.links')} rows={r.link_types} rowKey={(x) => x.code} columns={[
                  { key: 'what', header: t('reference.col.meaning'), cell: (x) => (ta ? <span lang="ta">{x.description_ta}</span> : x.description_en) },
                  { key: 'str', header: t('reference.col.strength'), cell: (x) => <Badge tone="neutral">{t(`reference.strength.${x.strength}`)}</Badge> },
                ]} />
              </Section>
              <Section id="status" title={t('reference.s.status')} source={t('reference.status_src')}>
                <ol>{r.status_order.map((x) => <li key={x.status}>{t(`status_label.${x.status}`, { defaultValue: x.status })}</li>)}</ol>
              </Section>
              <Section id="visits" title={t('reference.s.visits')} source={<>{ps} (d). {t('reference.visits_src')}</>}>
                <ol>{r.visit_outcomes.map((x) => <li key={x.code}>{t(`outcome.${x.code}`, { defaultValue: x.code })}</li>)}</ol>
              </Section>
              <Section id="changes" title={t('reference.s.changes')} source={<>{ps} (p). {t('reference.levels_are')} {ph}.</>}>
                <DataTable caption={t('reference.s.changes')} rows={r.change_types} rowKey={(x) => x.code} columns={[
                  { key: 'name', header: t('reference.col.ps_words'), cell: (x) => (ta ? <span lang="ta">{x.name_ta}</span> : x.name_en) },
                  { key: 'lv', header: t('reference.col.level'), cell: (x) => t(`monitoring.level.${x.level}`) },
                ]} />
              </Section>
              <Section id="brands" title={t('reference.s.brands')} source={<>{ph}. {t('reference.brands_src')}</>}>
                {r.brands.length === 0 ? <p>{t('reference.none')}</p> : (
                  <DataTable caption={t('reference.s.brands')} rows={r.brands} rowKey={(x) => x.name} columns={[
                    { key: 'name', header: t('reference.col.brand'), cell: (x) => <>{x.name}{x.synthetic && <div className="small">{t('case.synthetic')}</div>}</> },
                    { key: 'sector', header: t('reference.col.sector'), cell: (x) => x.sector, secondary: true },
                    { key: 'dom', header: t('reference.col.genuine'), cell: (x) => <span className="mono wrap">{x.domains.join(', ')}</span> },
                    { key: 'on', header: t('reference.col.in_use'), cell: (x) => yes(x.active) },
                  ]} />
                )}
                <h3 className={s.cardTitle}>{t('reference.allow')}</h3>
                {r.allow_list.length === 0 ? <p>{t('reference.none')}</p> : (
                  <DataTable caption={t('reference.allow')} rows={r.allow_list} rowKey={(x) => x.domain} columns={[
                    { key: 'dom', header: t('reference.col.domain'), cell: (x) => <span className="mono wrap">{x.domain}</span> },
                    { key: 'brand', header: t('reference.col.brand'), cell: (x) => x.brand ?? '-' },
                    { key: 'src', header: t('reference.col.source'), cell: (x) => <>{x.source}{x.synthetic && <div className="small">{t('case.synthetic')}</div>}</>, secondary: true },
                    { key: 'on', header: t('reference.col.in_use'), cell: (x) => yes(x.active) },
                  ]} />
                )}
              </Section>
            </>
          )
        }}
      </QueryView>
      <p className="small">{t('reference.note')}</p>
    </div>
  )
}
