// Frontend upgrade, Stage 3: shared components in src/ui and the data layer in src/api/query.ts.
// Each test checks a promise the officer depends on: words with every colour, Unknown never shown as safe, AI never
// shown as a decision, failures never shown as "nothing found".
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { QueryClientProvider, useQuery } from '@tanstack/react-query'
import i18n from '../i18n'
import type { ScoreNumbers } from '../cases'
import { ApiError, makeQueryClient, unwrap } from '../api/query'
import { RiskMeter } from '../ui/RiskMeter'
import { Badge } from '../ui/Badge'
import { AiBlock, AiValue, DecidedBy } from '../ui/Provenance'
import { Fact, FactList } from '../ui/Fact'
import { Hash, shortHash } from '../ui/Hash'
import { EvidenceCard } from '../ui/EvidenceCard'
import { Button } from '../ui/Button'
import { Message } from '../ui/Message'
import { EmptyState, QueryView } from '../ui/States'
import { DataTable, Pager, type Column } from '../ui/DataTable'
import { lazy, Suspense } from 'react'
import { ScreenBoundary } from '../app/ScreenBoundary'

beforeEach(async () => {
  await i18n.changeLanguage('en')
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const SHA = 'ab12cd34ef56'.padEnd(60, '0') + '9f9f'
const score = (x: Partial<ScoreNumbers>): ScoreNumbers => ({
  level: 'high', red_flag_pct: '62.5', pct_label: '62.5%', coverage_pct: '80', red_flags: 5, evaluated_criteria: 8, applicable_criteria: 10, ...x,
})

describe('RiskMeter', () => {
  it('shows the level in words with the percentage and how much was checked', () => {
    render(<RiskMeter score={score({})} />)
    const m = screen.getByRole('img')
    expect(m.getAttribute('aria-label')).toBe('Risk: High, 62.5% · 80% checked')
    expect(m.textContent).toContain('High')
  })

  it('never draws a missing score as Low', () => {
    render(<RiskMeter score={null} />)
    expect(screen.getByRole('img').getAttribute('aria-label')).toBe('Risk: Not scored yet')
    expect(screen.queryByText('Low')).toBeNull()
    cleanup()
    render(<RiskMeter score={score({ level: null, red_flag_pct: null })} />)
    expect(screen.getByRole('img').getAttribute('aria-label')).toBe('Risk: Not enough data')
    cleanup()
    render(<RiskMeter score={score({ level: null })} />)
    expect(screen.getByRole('img').textContent).toContain('Not enough checked')
  })

  it('fills one segment per level step', () => {
    const { container } = render(<RiskMeter score={score({ level: 'medium' })} />)
    const cells = container.querySelectorAll('[aria-hidden="true"] > span')
    expect(cells).toHaveLength(4)
    expect([...cells].map((c) => c.className.includes('on'))).toEqual([true, true, false, false])
  })

  it('speaks Tamil', async () => {
    await i18n.changeLanguage('ta')
    render(<RiskMeter score={null} />)
    expect(screen.getByRole('img').getAttribute('aria-label')).toBe('இடர்: இன்னும் மதிப்பிடப்படவில்லை')
  })
})

describe('AI and officer blocks', () => {
  it('an AI block always says it is a suggestion to check', () => {
    render(<AiBlock title="Website type">Fake banking website</AiBlock>)
    const region = screen.getByRole('region', { name: 'AI suggestion' })
    expect(region.textContent).toContain('AI')
    expect(region.textContent).toContain('Suggestion: check before use')
    expect(region.textContent).toContain('Fake banking website')
  })

  it('an AI value inside a sentence carries the AI mark', () => {
    render(<p>Type: <AiValue>Fake banking website</AiValue></p>)
    expect(screen.getByText('AI')).toBeTruthy()
  })

  it('a decision names the officer, role and time', () => {
    render(<DecidedBy name="SYNTHETIC Reviewer One" role="Reviewer" when="21 Dec, 10:42">Confirmed</DecidedBy>)
    expect(screen.getByRole('region', { name: "Officer's decision" }).textContent)
      .toContain('Decided by SYNTHETIC Reviewer One (Reviewer), 21 Dec, 10:42')
  })
})

describe('Fact', () => {
  it('Unknown says so with the reason and is never "not found" or "safe"', () => {
    render(<FactList><Fact label="Registrar" state="unknown" reason="The lookup timed out." source="RDAP" /></FactList>)
    const dd = screen.getByRole('definition')
    expect(dd.textContent).toContain('Unknown')
    expect(dd.textContent).toContain('The lookup timed out.')
    expect(dd.textContent).toContain('Source: RDAP')
    expect(dd.textContent).not.toMatch(/not found|safe/i)
  })

  it('None (checked, nothing there) is a different word from Unknown', () => {
    render(<FactList><Fact label="MX records" state="none" /></FactList>)
    expect(screen.getByRole('definition').textContent).toBe('None')
  })
})

describe('Hash and evidence card', () => {
  it('shows a short hash but keeps the full value readable and copyable', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } })
    render(<Hash value={SHA} />)
    expect(shortHash(SHA)).toBe('ab12cd34ef56…9f9f')
    const code = screen.getByTitle(SHA)
    expect(code.textContent).toContain(SHA)
    await userEvent.click(screen.getByRole('button', { name: 'Copy SHA-256' }))
    expect(writeText).toHaveBeenCalledWith(SHA)
    expect(await screen.findByText('Copied.')).toBeTruthy()
  })

  it('says so when copying is blocked', async () => {
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText: vi.fn().mockRejectedValue(new Error('denied')) } })
    render(<Hash value={SHA} />)
    await userEvent.click(screen.getByRole('button', { name: 'Copy SHA-256' }))
    expect(await screen.findByText('Could not copy. Select the value instead.')).toBeTruthy()
  })

  it('downloads only through the audited file route', () => {
    render(<EvidenceCard kind="Screenshot" sha256={SHA} size={12345} at="21 Dec, 10:42" />)
    const a = screen.getByRole('link', { name: 'Download' })
    expect(a.getAttribute('href')).toBe(`/api/v1/blobs/${SHA}`)
    expect(screen.getByText('12,345 bytes')).toBeTruthy()
    expect(screen.getByText('Every download is recorded in the audit log.')).toBeTruthy()
  })
})

describe('Button, Badge, Message', () => {
  it('a busy button says so and ignores presses', async () => {
    const press = vi.fn()
    render(<Button busy onClick={press}>Save</Button>)
    const b = screen.getByRole('button', { name: 'Save' })
    expect(b.getAttribute('aria-disabled')).toBe('true')
    await userEvent.click(b)
    expect(press).not.toHaveBeenCalled()
  })

  it('a badge is its word', () => {
    render(<Badge tone="bad" family="review">Confirmed scam</Badge>)
    expect(screen.getByText('Confirmed scam')).toBeTruthy()
  })

  it('errors are announced as alerts, success as status', () => {
    render(<><Message tone="error">Failed</Message><Message tone="success">Saved</Message></>)
    expect(screen.getByRole('alert').textContent).toContain('Failed')
    expect(screen.getByRole('status').textContent).toContain('Saved')
  })
})

describe('data layer', () => {
  it('turns each kind of failed call into one typed error', async () => {
    await expect(unwrap(Promise.resolve({ kind: 'ok', value: 7 }))).resolves.toBe(7)
    await expect(unwrap(Promise.resolve({ kind: 'unreachable' }))).rejects.toMatchObject({ kind: 'unreachable' })
    await expect(unwrap(Promise.resolve({ kind: 'signed_out' }))).rejects.toMatchObject({ kind: 'signed_out' })
    await expect(unwrap(Promise.resolve({ kind: 'error', status: 404 }))).rejects.toMatchObject({ kind: 'not_found' })
    await expect(unwrap(Promise.resolve({ kind: 'error', status: 403 }))).rejects.toMatchObject({ kind: 'refused', code: 'http_403' })
    await expect(unwrap(Promise.resolve({ kind: 'error', status: 409, detail: 'nothing_to_approve' })))
      .rejects.toMatchObject({ kind: 'refused', code: 'nothing_to_approve' })
  })

  function Thing({ fn }: { fn: () => Promise<string[]> }) {
    const q = useQuery({ queryKey: ['thing'], queryFn: fn })
    return (
      <QueryView query={q} isEmpty={(d) => d.length === 0} empty={<EmptyState title="No websites yet." />}>
        {(d) => <ul>{d.map((x) => <li key={x}>{x}</li>)}</ul>}
      </QueryView>
    )
  }
  const mount = (fn: () => Promise<string[]>, onSignedOut = () => {}) =>
    render(<QueryClientProvider client={makeQueryClient(onSignedOut)}><Thing fn={fn} /></QueryClientProvider>)

  it('shows loading, then the data', async () => {
    mount(() => Promise.resolve(['a.test']))
    expect(screen.getByRole('status').textContent).toBe('Loading…')
    expect(await screen.findByText('a.test')).toBeTruthy()
  })

  it('an empty answer is an empty state; a failure is an error with Try again, never "nothing found"', async () => {
    mount(() => Promise.resolve([]))
    expect(await screen.findByText('No websites yet.')).toBeTruthy()
    cleanup()
    const fn = vi.fn().mockRejectedValueOnce(new ApiError('unreachable')).mockResolvedValueOnce(['b.test'])
    mount(fn)
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('THADAM is not answering')
    expect(screen.queryByText('No websites yet.')).toBeNull()
    await userEvent.click(within(alert).getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('b.test')).toBeTruthy()
    expect(fn).toHaveBeenCalledTimes(2) // once, then only on the officer's press: no automatic retry
  })

  it('a refusal code becomes its plain sentence', async () => {
    mount(() => Promise.reject(new ApiError('refused', 403, 'http_403')))
    expect((await screen.findByRole('alert')).textContent).toContain('Your role may not do this.')
  })

  it('a signed-out answer ends the session', async () => {
    const out = vi.fn()
    mount(() => Promise.reject(new ApiError('signed_out', 401)), out)
    await waitFor(() => expect(out).toHaveBeenCalledTimes(1))
  })
})

describe('DataTable and Pager', () => {
  type Row = { id: number; name: string; n: number }
  const rows: Row[] = [{ id: 1, name: 'a.test', n: 3 }, { id: 2, name: 'b.test', n: 1 }]
  const cols: Column<Row>[] = [
    { key: 'name', header: 'Website', cell: (r) => r.name },
    { key: 'n', header: 'Complaints', cell: (r) => r.n, sortable: true, align: 'end' },
  ]

  it('has a caption, row headers and sort state on the header', async () => {
    const onSort = vi.fn()
    render(<DataTable caption="Websites" columns={cols} rows={rows} rowKey={(r) => String(r.id)} sort={{ key: 'n', dir: 'desc' }} onSort={onSort} />)
    const table = screen.getByRole('table', { name: 'Websites' })
    expect(within(table).getByRole('rowheader', { name: 'a.test' })).toBeTruthy()
    const th = within(table).getByRole('columnheader', { name: /Complaints/ })
    expect(th.getAttribute('aria-sort')).toBe('descending')
    await userEvent.click(within(th).getByRole('button'))
    expect(onSort).toHaveBeenCalledWith('n', 'asc')
  })

  it('selects rows and the whole page for actions that decide nothing', async () => {
    let sel = new Set<string>()
    const { rerender } = render(<DataTable caption="Websites" columns={cols} rows={rows} rowKey={(r) => String(r.id)}
      selected={sel} onSelect={(s) => (sel = s)} />)
    await userEvent.click(screen.getByRole('checkbox', { name: 'Select all rows on this page' }))
    expect([...sel]).toEqual(['1', '2'])
    rerender(<DataTable caption="Websites" columns={cols} rows={rows} rowKey={(r) => String(r.id)} selected={sel} onSelect={(s) => (sel = s)} />)
    await userEvent.click(screen.getByRole('checkbox', { name: 'Select row 2' }))
    expect([...sel]).toEqual(['1'])
  })

  it('shows the empty state instead of an empty table', () => {
    render(<DataTable caption="Websites" columns={cols} rows={[]} rowKey={(r) => String(r.id)} empty={<EmptyState title="No websites yet." />} />)
    expect(screen.queryByRole('table')).toBeNull()
    expect(screen.getByText('No websites yet.')).toBeTruthy()
  })

  it('pages say where you are; ends are disabled', async () => {
    const onPage = vi.fn()
    render(<Pager offset={0} limit={50} shown={50} total={120} onPage={onPage} />)
    expect(screen.getByText('1–50 of 120')).toBeTruthy()
    expect((screen.getByRole('button', { name: /Previous/ }) as HTMLButtonElement).disabled).toBe(true)
    await userEvent.click(screen.getByRole('button', { name: /Next/ }))
    expect(onPage).toHaveBeenCalledWith(50)
    cleanup()
    render(<Pager offset={100} limit={50} shown={20} total={120} onPage={onPage} />)
    expect(screen.getByText('101–120 of 120')).toBeTruthy()
    expect((screen.getByRole('button', { name: /Next/ }) as HTMLButtonElement).disabled).toBe(true)
  })
})

describe('ScreenBoundary (Stage 8)', () => {
  it('a screen whose file cannot be loaded shows a sentence and Reload, never a blank page', async () => {
    const quiet = vi.spyOn(console, 'error').mockImplementation(() => {})
    const Gone = lazy(() => Promise.reject(new Error('Failed to fetch dynamically imported module')))
    render(
      <ScreenBoundary>
        <Suspense fallback={<p>waiting</p>}><Gone /></Suspense>
      </ScreenBoundary>,
    )
    expect((await screen.findByRole('alert')).textContent).toContain('This screen could not be shown')
    expect(screen.getByRole('button', { name: 'Reload page' })).toBeTruthy()
    quiet.mockRestore()
  })
})
