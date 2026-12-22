// The Online / Offline switch on System health (C54).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from '../App'
import i18n from '../i18n'
import { HEALTHY, LAB_MODE, ME_ANALYST, ONLINE, serve, type Reply } from './fixtures'

const fetchMock = vi.fn()
const SWITCH = 'POST /api/v1/network-mode'

beforeEach(async () => {
  localStorage.clear()
  window.history.replaceState(null, '', '/health')
  await i18n.changeLanguage('en')
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

async function open(body: unknown = ONLINE, answer: Reply = [{ network_mode: 'offline' }, 200], me: object = ME_ANALYST) {
  serve(fetchMock, { 'GET /api/v1/auth/me': [me, 200], 'GET /api/v1/health': [body, 200], [SWITCH]: answer })
  render(<App />)
  await screen.findByRole('table')
}
const button = (name: string) => screen.getByRole('button', { name })
const pressed = (name: string) => button(name).getAttribute('aria-pressed')
const sent = () => fetchMock.mock.calls.filter((c) => c[0] === '/api/v1/network-mode').map((c) => JSON.parse(c[1].body))

describe('Online / Offline switch', () => {
  it('shows the current mode, switches it, and the footer follows', async () => {
    await open()
    expect([pressed('Online'), pressed('Offline')]).toEqual(['true', 'false'])
    expect(screen.getByText(/THADAM can visit websites/)).toBeTruthy()
    await userEvent.click(button('Offline'))
    await waitFor(() => expect(pressed('Offline')).toBe('true'))
    expect(sent()).toEqual([{ mode: 'offline' }])
    expect(screen.getByText(/THADAM does not visit websites/)).toBeTruthy()
    expect(screen.getByRole('contentinfo').textContent).toContain('Internet: off')
    expect(document.activeElement).toBe(button('Offline'))
  })

  it('sends nothing when the current mode is pressed', async () => {
    await open()
    await userEvent.click(button('Online'))
    expect(sent()).toEqual([])
  })

  it('keeps the old mode and says so when the change fails', async () => {
    await open(ONLINE, [{ detail: 'x' }, 500])
    await userEvent.click(button('Offline'))
    expect((await screen.findByRole('alert')).textContent).toContain('could not be changed')
    expect(pressed('Online')).toBe('true')
  })

  it('cannot go Online when the administrator has set this computer to offline', async () => {
    await open(HEALTHY)
    expect(screen.getByText(/set this computer to stay offline/)).toBeTruthy()
    await userEvent.click(button('Online'))
    expect(sent()).toEqual([])
  })

  it('has no switch in lab mode', async () => {
    await open(LAB_MODE)
    expect(screen.queryByRole('button', { name: 'Online' })).toBeNull()
    expect(screen.getByText(/Practice mode/)).toBeTruthy()
  })

  it('an Auditor sees the mode but cannot change it', async () => {
    await open(ONLINE, undefined, { ...ME_ANALYST, role: 'auditor' })
    expect(screen.getByText(/can see this but not change it/)).toBeTruthy()
    await userEvent.click(button('Offline'))
    expect(sent()).toEqual([])
  })

  it('never guesses a mode the server could not read', async () => {
    await open({ ...ONLINE, network_mode: null })
    expect([pressed('Online'), pressed('Offline')]).toEqual(['false', 'false'])
    expect(screen.getByRole('contentinfo').textContent).not.toMatch(/Internet: (off|on|lab)/)
  })
})
