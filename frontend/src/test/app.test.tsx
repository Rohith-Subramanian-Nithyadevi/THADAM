import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from '../App'
import i18n, { LANGUAGE_KEY } from '../i18n'
import { TEXT_SIZE_KEY } from '../components/Shell'
import { HEALTHY, LAB_MODE, ME_ADMIN, QUEUE_DOWN, STRANGE_CODE, serve, type Reply } from './fixtures'

const fetchMock = vi.fn()

beforeEach(async () => {
  localStorage.clear()
  window.history.replaceState(null, '', '/health') // Stage 7 (C59): System health moved from / to /health
  await i18n.changeLanguage('en')
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

// Signed in as the SYNTHETIC Admin; the health answer is the one given.
function signedIn(health: Reply) {
  serve(fetchMock, { 'GET /api/v1/auth/me': [ME_ADMIN, 200], 'GET /api/v1/health': health })
}

const offline: Reply = () => {
  throw new TypeError('Failed to fetch')
}

const healthCalls = () => fetchMock.mock.calls.filter((c) => c[0] === '/api/v1/health').length

async function showHealth(body = HEALTHY, status = 200) {
  signedIn([body, status])
  render(<App />)
  return await screen.findByRole('table')
}

describe('System health screen', () => {
  it('asks the real endpoint and shows every part with a plain word and sentence', async () => {
    const table = await showHealth()
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/health', expect.objectContaining({ cache: 'no-store' }))
    const rows = within(table).getAllByRole('row').slice(1)
    expect(rows).toHaveLength(7)
    expect(within(rows[0]).getByText('Database')).toBeTruthy()
    expect(within(rows[0]).getByText('Working')).toBeTruthy()
    expect(within(rows[0]).getByText('Records can be saved and read.')).toBeTruthy()
    expect(within(rows[2]).getByText('1 background worker answered.')).toBeTruthy()
    expect(within(rows[3]).getByText('Timed jobs last ran 12 seconds ago.')).toBeTruthy()
    expect(within(rows[4]).getByText('Not working')).toBeTruthy()
  })

  it('shows how many complaints wait for AI suggestions, in English and Tamil (F07)', async () => {
    const table = await showHealth()
    const row = within(table).getAllByRole('row')[6]
    expect(within(row).getByText('Waiting for AI suggestions')).toBeTruthy()
    expect(within(row).getByText(/^37 complaints are waiting for AI suggestions\./)).toBeTruthy()
    await i18n.changeLanguage('ta')
    expect(await within(row).findByText(/^37 புகார்கள் AI பரிந்துரைக்குக் காத்திருக்கின்றன\./)).toBeTruthy()
  })

  it('never shows version numbers or technical detail to the officer', async () => {
    await showHealth()
    expect(document.body.textContent).not.toMatch(/PostgreSQL|Redis 8|16\.16|host\.docker\.internal|0\.1\.0/)
  })

  it('shows overall Working when the server says ok', async () => {
    await showHealth()
    const overall = screen.getByRole('status', { name: 'Overall' })
    expect(within(overall).getByText('Working')).toBeTruthy()
    expect(within(overall).getByText('All parts needed for daily work are working.')).toBeTruthy()
  })

  it('shows Not working and Could not check when the job queue is down (503 answer)', async () => {
    const table = await showHealth(QUEUE_DOWN, 503)
    const overall = screen.getByRole('status', { name: 'Overall' })
    expect(within(overall).getByText('Not working')).toBeTruthy()
    expect(within(table).getAllByText('Could not check')).toHaveLength(3)
    expect(within(table).getAllByText('Cannot be checked while the job queue is not answering.')).toHaveLength(3)
  })

  it('says THADAM is not answering, and hides the table, when the server cannot be reached', async () => {
    signedIn(offline)
    render(<App />)
    await screen.findByText('THADAM is not answering. Tell your system administrator.')
    const overall = screen.getByRole('status', { name: 'Overall' })
    expect(within(overall).getByText('Could not check')).toBeTruthy()
    expect(screen.queryByRole('table')).toBeNull()
  })

  it('treats a non-JSON answer as not answering, never as Working', async () => {
    signedIn(() => new Response('<html>proxy error</html>', { status: 502 }))
    render(<App />)
    await screen.findByText('THADAM is not answering. Tell your system administrator.')
    const overall = screen.getByRole('status', { name: 'Overall' })
    expect(within(overall).queryByText('Working')).toBeNull()
    expect(within(overall).getByText('Could not check')).toBeTruthy()
  })

  it('uses a safe sentence for a reason code the UI does not know', async () => {
    await showHealth(STRANGE_CODE)
    expect(screen.getByText('No plain explanation is available for this result.')).toBeTruthy()
  })

  it('checks again only when asked, and disables the button while checking', async () => {
    await showHealth()
    expect(healthCalls()).toBe(1)
    let release: (r: Response) => void = () => {}
    signedIn(() => new Promise<Response>((res) => (release = res)))
    const button = screen.getByRole('button', { name: 'Check again' })
    button.focus()
    await userEvent.keyboard('{Enter}')
    expect(healthCalls()).toBe(2)
    const busy = screen.getByRole('button', { name: 'Checking…' })
    expect(busy.getAttribute('aria-disabled')).toBe('true')
    await userEvent.click(busy) // a second press while checking does nothing
    expect(healthCalls()).toBe(2)
    release(new Response(JSON.stringify(HEALTHY), { status: 200 }))
    const again = await screen.findByRole('button', { name: 'Check again' })
    // Keyboard users keep their place: focus stays on the button through the whole check.
    expect(document.activeElement).toBe(again)
  })
})

describe('Shell', () => {
  it('shows THADAM and only the menu items that work for an Admin', async () => {
    await showHealth()
    expect(screen.getByText('THADAM')).toBeTruthy()
    const nav = screen.getByRole('navigation', { name: 'Main menu' })
    const links = within(nav).getAllByRole('link')
    expect(links.map((a) => a.textContent)).toEqual(['Dashboard', 'Reports', 'Activity log', 'Users', 'Settings'])
    expect(links[4].getAttribute('aria-current')).toBe('page') // System health is the first screen of Settings
    const inside = screen.getByRole('navigation', { name: 'Settings' })
    expect(within(inside).getAllByRole('link').map((a) => a.textContent)).toEqual(['System health', 'Rules', 'Reference lists', 'Blacklists'])
  })

  it('switches to Tamil and back, remembers the choice and sets the page language', async () => {
    await showHealth()
    await userEvent.click(screen.getByRole('button', { name: 'தமிழ்' }))
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('அமைப்பு நிலை')
    expect(screen.getAllByText('இயங்குகிறது').length).toBeGreaterThan(0)
    expect(localStorage.getItem(LANGUAGE_KEY)).toBe('ta')
    expect(document.documentElement.lang).toBe('ta')
    expect(screen.getByRole('button', { name: 'தமிழ்' }).getAttribute('aria-pressed')).toBe('true')

    await userEvent.click(screen.getByRole('button', { name: 'English' }))
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('System health')
    expect(localStorage.getItem(LANGUAGE_KEY)).toBe('en')
    expect(document.documentElement.lang).toBe('en')
  })

  it('text size buttons scale the work area, show the pressed size and remember it', async () => {
    await showHealth()
    const group = screen.getByRole('group', { name: 'Text size' })
    expect(within(group).getByRole('button', { name: 'Normal text' }).getAttribute('aria-pressed')).toBe('true')
    await userEvent.click(within(group).getByRole('button', { name: 'Larger text' }))
    expect(within(group).getByRole('button', { name: 'Larger text' }).getAttribute('aria-pressed')).toBe('true')
    expect(document.documentElement.style.getPropertyValue('--text-zoom')).toBe('1.25')
    expect(localStorage.getItem(TEXT_SIZE_KEY)).toBe('xl')
    await userEvent.click(within(group).getByRole('button', { name: 'Normal text' }))
    expect(document.documentElement.style.getPropertyValue('--text-zoom')).toBe('1')
    expect(localStorage.getItem(TEXT_SIZE_KEY)).toBe('m')
  })

  it('shows the lab banner only in lab mode', async () => {
    await showHealth(LAB_MODE)
    expect(screen.getByText(/next to your own files\. Only/)).toBeTruthy()
    cleanup()
    await showHealth(HEALTHY)
    expect(screen.queryByText(/next to your own files\. Only/)).toBeNull()
  })

  it('footer states where THADAM runs, the internet setting and human verification', async () => {
    await showHealth(HEALTHY)
    const footer = screen.getByRole('contentinfo')
    expect(footer.textContent).toContain('Runs on this computer only')
    expect(footer.textContent).toContain('Internet: off')
    expect(footer.textContent).toContain('an officer verifies every result')
    cleanup()
    await showHealth(LAB_MODE)
    expect(screen.getByRole('contentinfo').textContent).toContain('Internet: lab only (synthetic sites)')
  })

  it('footer does not guess the internet setting before the server answers', async () => {
    signedIn(offline)
    render(<App />)
    await screen.findByText('THADAM is not answering. Tell your system administrator.')
    await waitFor(() => expect(screen.getByRole('contentinfo').textContent).not.toMatch(/Internet: (off|on|lab)/))
  })
})
