// Stage 6 (Stage 2 design S13): every sealed evidence bundle in one list, newest first (B13), with the case it belongs
// to and the draft notice it was sealed for. From here an officer or the Auditor checks a seal, downloads the ZIP or the
// DRAFT Section 63(4)(c) certificate, or goes to "Verify a bundle" for a file that came back from elsewhere.
// Every download and check is written to the audit log by the server. Website addresses are text, never links.
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { useMutation, useQuery } from '@tanstack/react-query'
import type { Me } from '../api'
import { unwrap } from '../api/query'
import { Link, setSearch, useLocation } from '../app/router'
import { href } from '../app/routes'
import { BUNDLES_PAGE, getAllBundles, verifyBundle, type BundleRow, type Checked } from '../cases'
import { when } from '../components/CaseBits'
import { useRefusal } from '../components/load'
import { Button } from '../ui/Button'
import { DataTable, Pager, type Column } from '../ui/DataTable'
import { Hash } from '../ui/Hash'
import { EmptyState, ErrorState, LoadingState } from '../ui/States'
import s from './Website.module.css'
import { PageHead } from '../ui/Info'

export default function EvidencePage({ me }: { me: Me }) {
  const { t } = useTranslation()
  const refusal = useRefusal()
  const { search } = useLocation()
  const find = (search.get('find') ?? '').slice(0, 200)
  const offset = Math.max(0, Math.floor(Number(search.get('offset')) || 0))
  const [typed, setTyped] = useState(find)
  const q = useQuery({ queryKey: ['bundles', find, offset], queryFn: () => unwrap(getAllBundles({ find, offset })), placeholderData: (p) => p })
  const [checked, setChecked] = useState<Record<number, Checked | string>>({})
  const check = useMutation({
    mutationFn: async (id: number) => ({ id, r: await verifyBundle(id) }),
    onSuccess: ({ id, r }) => {
      if (r.kind === 'signed_out') return
      setChecked((c) => ({ ...c, [id]: r.kind === 'ok' ? r.value : refusal(r) }))
    },
  })

  const submit = (e: FormEvent) => {
    e.preventDefault()
    setSearch({ find: typed.trim() || null, offset: null }, { push: true })
  }

  const columns: Column<BundleRow>[] = [
    {
      key: 'bundle', header: t('evidence.col.bundle'),
      cell: (b) => (
        <>
          <b>{t('case.b.one', { id: b.id })}</b>
          {b.synthetic && <div className="small">{t('case.synthetic')}</div>}
          <Hash value={b.manifest_sha256} label={t('evidence.manifest')} />
        </>
      ),
    },
    {
      key: 'case', header: t('evidence.col.case'),
      cell: (b) => (
        <>
          <Link to={`${href('case', { id: b.record_id })}?tab=evidence`} className="wrap">{b.website}</Link>
          <div className="small">{b.ncrp_ack_no}</div>
        </>
      ),
    },
    { key: 'by', header: t('evidence.col.by'), cell: (b) => <>{b.created_by}<div className="small">{when(b.created_at)}</div></> },
    {
      key: 'notice', header: t('evidence.col.notice'), secondary: true,
      cell: (b) => (b.notice ? <span className="mono">{b.notice.ref_no}</span> : <span className="small">{t('evidence.no_notice')}</span>),
    },
    {
      key: 'do', width: '30%', header: t('evidence.col.do'),
      cell: (b) => {
        const c = checked[b.id]
        return (
          <>
            <div className="rowacts">
              <button type="button" className="mini" aria-label={t('evidence.check_one', { id: b.id })}
                onClick={() => check.mutate(b.id)}>{t('case.b.verify')}</button>
              <a className="file" href={`/api/v1/evidence-bundles/${b.id}/download`} download aria-label={t('evidence.zip_one', { id: b.id })}>{t('case.b.download')}</a>
              <a className="file" href={`/api/v1/evidence-bundles/${b.id}/certificate.docx`} download aria-label={t('evidence.cert_one', { id: b.id })}>{t('evidence.cert')}</a>
            </div>
            {typeof c === 'string' && <p className="err" role="alert">{c}</p>}
            {c && typeof c !== 'string' && (c.valid
              ? <p className="done" role="status">{t('case.b.valid', { n: c.files_checked })}</p>
              : (
                <div className="err" role="alert">{t('case.b.invalid')}
                  <ul className="vals">{c.problems.map((p, i) => <li key={i}><span className="mono">{p.file}</span>: {p.problem}</li>)}</ul>
                </div>
              ))}
          </>
        )
      },
    },
  ]

  return (
    <div className={s.page}>
      <PageHead title={t('evidence.title')} info={[t('evidence.what'), t('evidence.how'), t('evidence.note')]}>
        <Link to={href('verify')} className="go">{t('evidence.verify_link')}</Link>
      </PageHead>
      <form className="filters" role="search" onSubmit={submit} aria-label={t('evidence.find')}>
        <div className="wide">
          <label htmlFor="ev-find">{t('evidence.find')}</label>
          <input className="field" id="ev-find" type="search" value={typed} maxLength={200} onChange={(e) => setTyped(e.target.value)} />
        </div>
        <div>
          <Button type="submit">{t('site.find_go')}</Button>
          {find && <Button kind="text" size="sm" onClick={() => { setTyped(''); setSearch({ find: null, offset: null }, { push: true }) }}>{t('site.clear')}</Button>}
        </div>
      </form>
      {q.isError && <ErrorState error={q.error} onRetry={() => void q.refetch()} />}
      {q.isPending && <LoadingState lines={6} />}
      {q.data && (
        <>
          <p className="small" role="status">{t('evidence.count', { count: q.data.total })}</p>
          <DataTable quiet caption={t('evidence.caption')} columns={columns} rows={q.data.bundles} rowKey={(b) => String(b.id)}
            busy={q.isFetching}
            empty={find ? <p className="box body pad">{t('evidence.empty_find')}</p> : <EmptyState title={t(me.role === 'auditor' ? 'evidence.empty_auditor' : 'evidence.empty')} />} />
          <Pager offset={offset} limit={BUNDLES_PAGE} shown={q.data.bundles.length} total={q.data.total}
            onPage={(o) => setSearch({ offset: o ? String(o) : null }, { push: true })} />
        </>
      )}
    </div>
  )
}
