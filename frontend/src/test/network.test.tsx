// The Offline / Lab / Online switch on System health (C54, C61).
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
    expect(screen.getByText(/THADAM can visit real websites/)).toBeTruthy()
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

  it('goes Online from a computer that started offline', async () => {
    await open(HEALTHY, [{ network_mode: 'online' }, 200])
    await userEvent.click(button('Online'))
    await waitFor(() => expect(pressed('Online')).toBe('true'))
    expect(sent()).toEqual([{ mode: 'online' }])
  })

  it('switches to Lab, shows the lab strip, and leaves Lab again', async () => {
    await open(ONLINE, [{ network_mode: 'lab' }, 200])
    expect(screen.queryByText('LAB MODE.')).toBeNull()
    await userEvent.click(button('Lab'))
    await waitFor(() => expect(pressed('Lab')).toBe('true'))
    expect(screen.getByText('LAB MODE.')).toBeTruthy()
    expect(screen.getByRole('contentinfo').textContent).toContain('Internet: lab only')
    cleanup()
    fetchMock.mockReset()
    await open(LAB_MODE)
    await userEvent.click(button('Offline'))
    await waitFor(() => expect(screen.queryByText('LAB MODE.')).toBeNull())
    expect(sent()).toEqual([{ mode: 'offline' }])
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
