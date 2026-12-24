import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from '../App'
import i18n from '../i18n'
import { ENROL_URI, HEALTHY, ME_ADMIN, ME_ANALYST, serve, type Reply } from './fixtures'

const fetchMock = vi.fn()

beforeEach(async () => {
  localStorage.clear()
  window.history.replaceState(null, '', '/')
  await i18n.changeLanguage('en')
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const SIGNED_OUT: Reply = [{ detail: 'login_required' }, 401]

function sent(path: string) {
  const call = fetchMock.mock.calls.find((c) => c[0] === path && c[1]?.method === 'POST')
  return call ? { body: call[1].body ? JSON.parse(String(call[1].body)) : null, headers: call[1].headers as Record<string, string> } : null
}

async function typePassword(username = 'demo.analyst1', password = 'x'.repeat(20)) {
  await userEvent.type(await screen.findByLabelText('User name'), username)
  await userEvent.type(screen.getByLabelText('Password'), password)
  await userEvent.click(screen.getByRole('button', { name: 'Continue' }))
}

describe('Sign in', () => {
  it('opens on Sign in when nobody is signed in, with no menu', async () => {
    serve(fetchMock, { 'GET /api/v1/auth/me': SIGNED_OUT })
    render(<App />)
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in' })).toBeTruthy()
    expect(screen.queryByRole('navigation')).toBeNull()
    // Focus moves in an effect just after the first paint, so wait for it (a strict check raced under load).
    await waitFor(() => expect(document.activeElement).toBe(screen.getByLabelText('User name')))
  })

  it('Show and Hide switch the password box between hidden and plain text', async () => {
    serve(fetchMock, { 'GET /api/v1/auth/me': SIGNED_OUT })
    render(<App />)
    const box = (await screen.findByLabelText('Password')) as HTMLInputElement
    expect(box.type).toBe('password')
    await userEvent.click(screen.getByRole('button', { name: 'Show password' }))
    expect(box.type).toBe('text')
    const hide = screen.getByRole('button', { name: 'Hide password' })
    expect(hide.getAttribute('aria-pressed')).toBe('true')
    await userEvent.click(hide)
    expect(box.type).toBe('password')
  })

  it('password, then code, then the health screen', async () => {
    let me: Reply = SIGNED_OUT
    serve(fetchMock, {
      'GET /api/v1/auth/me': (i) => (typeof me === 'function' ? me(i) : new Response(JSON.stringify(me[0]), { status: me[1] })),
      'POST /api/v1/auth/login': [{ next: 'totp' }, 200],
      'POST /api/v1/auth/totp': () => {
        me = [ME_ANALYST, 200]
        return new Response(JSON.stringify(ME_ANALYST), { status: 200 })
      },
      'GET /api/v1/health': [HEALTHY, 200],
    })
    render(<App />)
    await typePassword()
    expect(sent('/api/v1/auth/login')!.body).toEqual({ username: 'demo.analyst1', password: 'x'.repeat(20) })
    // Every change carries the THADAM header (cross-site guard, DECISIONS D20).
    expect(sent('/api/v1/auth/login')!.headers['X-Requested-With']).toBe('thadam')

    expect(await screen.findByRole('heading', { level: 1, name: 'Enter your code' })).toBeTruthy()
    await userEvent.type(screen.getByLabelText('6-digit code'), '123456')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(sent('/api/v1/auth/totp')!.body).toEqual({ code: '123456' })

    expect(await screen.findByRole('heading', { level: 1, name: 'Dashboard' })).toBeTruthy()
    const banner = screen.getByRole('group', { name: 'Signed in' })
    expect(within(banner).getByText('SYNTHETIC Analyst One')).toBeTruthy()
    expect(within(banner).getByText('Analyst')).toBeTruthy()
    expect(within(banner).getByRole('button', { name: 'Sign out' })).toBeTruthy()
    // What THADAM is stays one press away, beside its name.
    expect(screen.queryByText(/Cyber Patrol Workbench/)).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: 'About: THADAM' }))
    expect(screen.getByRole('note').textContent).toMatch(/Cyber Patrol Workbench/)
    // An Analyst does not see Approvals, the activity log or Users.
    const nav = screen.getByRole('navigation', { name: 'Main menu' })
    expect(within(nav).getAllByRole('link').map((a) => a.textContent)).toEqual(['Dashboard', 'Complaints', 'Websites', 'Scam details', 'Linked scams', 'Watchlist', 'Notices', 'Evidence', 'Reports', 'Settings'])
  })

  it('after the code the Dashboard opens, whichever page was open before signing in', async () => {
    window.history.replaceState(null, '', '/complaints?show=to_decide')
    serve(fetchMock, {
      'GET /api/v1/auth/me': SIGNED_OUT,
      'POST /api/v1/auth/login': [{ next: 'totp' }, 200],
      'POST /api/v1/auth/totp': [ME_ANALYST, 200],
      'GET /api/v1/health': [HEALTHY, 200],
    })
    render(<App />)
    await typePassword()
    await userEvent.type(await screen.findByLabelText('6-digit code'), '123456')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Dashboard' })).toBeTruthy()
    expect(window.location.pathname + window.location.search).toBe('/')
  })

  it('wrong password: one message that does not say which part was wrong', async () => {
    serve(fetchMock, { 'GET /api/v1/auth/me': SIGNED_OUT, 'POST /api/v1/auth/login': [{ detail: 'login_failed' }, 401] })
    render(<App />)
    await typePassword()
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toBe(
      'The user name or password is not correct. After 5 wrong tries in a row the account is locked for 15 minutes.')
    // The password box is emptied; the user name stays.
    expect((screen.getByLabelText('Password') as HTMLInputElement).value).toBe('')
    expect((screen.getByLabelText('User name') as HTMLInputElement).value).toBe('demo.analyst1')
  })

  it('locked account', async () => {
    serve(fetchMock, { 'GET /api/v1/auth/me': SIGNED_OUT, 'POST /api/v1/auth/login': [{ detail: 'account_locked' }, 423] })
    render(<App />)
    await typePassword()
    expect((await screen.findByRole('alert')).textContent).toBe(
      'This account is locked after too many wrong tries. Wait up to 15 minutes, or ask your administrator to unlock it.')
  })

  it('says THADAM is not answering when the server cannot be reached', async () => {
    serve(fetchMock, {
      'GET /api/v1/auth/me': () => {
        throw new TypeError('Failed to fetch')
      },
    })
    render(<App />)
    expect(await screen.findByText('THADAM is not answering. Tell your system administrator.')).toBeTruthy()
  })

  it('does not send empty boxes', async () => {
    serve(fetchMock, { 'GET /api/v1/auth/me': SIGNED_OUT })
    render(<App />)
    await userEvent.click(await screen.findByRole('button', { name: 'Continue' }))
    expect(sent('/api/v1/auth/login')).toBeNull()
    expect((await screen.findByRole('alert')).textContent).toBe('Fill in both boxes.')
  })

  it('wrong code: message, box emptied, still on the code step', async () => {
    serve(fetchMock, {
      'GET /api/v1/auth/me': SIGNED_OUT,
      'POST /api/v1/auth/login': [{ next: 'totp' }, 200],
      'POST /api/v1/auth/totp': [{ detail: 'login_failed' }, 401],
    })
    render(<App />)
    await typePassword()
    await userEvent.type(await screen.findByLabelText('6-digit code'), '000000')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect((await screen.findByRole('alert')).textContent).toBe(
      'That code is not correct, or it was already used. Wait for the next code and try again.')
    expect((screen.getByLabelText('6-digit code') as HTMLInputElement).value).toBe('')
  })

  it('code step timed out: back to the password step with a reason', async () => {
    serve(fetchMock, {
      'GET /api/v1/auth/me': SIGNED_OUT,
      'POST /api/v1/auth/login': [{ next: 'totp' }, 200],
      'POST /api/v1/auth/totp': [{ detail: 'login_required' }, 401],
    })
    render(<App />)
    await typePassword()
    await userEvent.type(await screen.findByLabelText('6-digit code'), '123456')
    await userEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in' })).toBeTruthy()
    expect(screen.getByRole('alert').textContent).toBe('Too much time passed. Please start again.')
  })

  it('first sign-in shows the setup key from the server, grouped in fours', async () => {
    serve(fetchMock, {
      'GET /api/v1/auth/me': SIGNED_OUT,
      'POST /api/v1/auth/login': [{ next: 'totp_enrol', otpauth_uri: ENROL_URI }, 200],
    })
    render(<App />)
    await typePassword('new.analyst')
    expect(await screen.findByRole('heading', { level: 1, name: 'Set up your code app' })).toBeTruthy()
    expect(screen.getByText('JBSW Y3DP EHPK 3PXP K4ZQ 6MRA')).toBeTruthy()
    expect(screen.getByText(/Account: THADAM: new\.analyst/)).toBeTruthy()
    expect(screen.getByLabelText('6-digit code')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Confirm and sign in' })).toBeTruthy()
    // No QR code is offered (not built).
    expect(screen.queryByText(/QR/)).toBeNull()
  })

  it('Start again returns to the password step', async () => {
    serve(fetchMock, { 'GET /api/v1/auth/me': SIGNED_OUT, 'POST /api/v1/auth/login': [{ next: 'totp' }, 200] })
    render(<App />)
    await typePassword()
    await userEvent.click(await screen.findByRole('button', { name: 'Start again' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in' })).toBeTruthy()
  })

  it('works in Tamil', async () => {
    serve(fetchMock, { 'GET /api/v1/auth/me': SIGNED_OUT })
    render(<App />)
    await screen.findByRole('heading', { level: 1, name: 'Sign in' })
    await userEvent.click(screen.getByRole('button', { name: 'தமிழ்' }))
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('உள்நுழைவு')
    expect(screen.getByLabelText('பயனர் பெயர்')).toBeTruthy()
  })
})

describe('Signed in', () => {
  it('Sign out ends the session and shows Sign in', async () => {
    serve(fetchMock, {
      'GET /api/v1/auth/me': [ME_ADMIN, 200],
      'GET /api/v1/health': [HEALTHY, 200],
      'POST /api/v1/auth/logout': [null, 204],
    })
    render(<App />)
    await userEvent.click(await screen.findByRole('button', { name: 'Sign out' }))
    expect(sent('/api/v1/auth/logout')).not.toBeNull()
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in' })).toBeTruthy()
  })

  it('a session that ends while working returns to Sign in with a reason', async () => {
    serve(fetchMock, {
      'GET /api/v1/auth/me': [ME_ADMIN, 200],
      'GET /api/v1/health': [HEALTHY, 200],
      'GET /api/v1/users': [{ detail: 'session_expired' }, 401],
    })
    render(<App />)
    const nav = await screen.findByRole('navigation', { name: 'Main menu' })
    await userEvent.click(within(nav).getByRole('link', { name: 'Users' }))
    expect(await screen.findByRole('heading', { level: 1, name: 'Sign in' })).toBeTruthy()
    expect(screen.getByRole('alert').textContent).toBe('Your session has ended. Please sign in again.')
  })
})
