import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import App from '../App'
import i18n from '../i18n'
import { HEALTHY, ME_ADMIN, ME_ANALYST, USERS, serve, type Reply } from './fixtures'

const fetchMock = vi.fn()

beforeEach(async () => {
  localStorage.clear()
  window.history.replaceState(null, '', '/users')
  await i18n.changeLanguage('en')
  fetchMock.mockReset()
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

function requests(method: string, path: string) {
  return fetchMock.mock.calls
    .filter((c) => c[0] === path && (c[1]?.method ?? 'GET') === method)
    .map((c) => (c[1]?.body ? JSON.parse(String(c[1].body)) : null))
}

async function openUsers(extra: Record<string, Reply> = {}) {
  serve(fetchMock, { 'GET /api/v1/auth/me': [ME_ADMIN, 200], 'GET /api/v1/users': [USERS, 200], ...extra })
  render(<App />)
  return await screen.findByRole('table')
}

const rowOf = (table: HTMLElement, username: string) =>
  within(table).getByText(username).closest('tr') as HTMLElement

describe('Users screen', () => {
  it('lists every account with plain words for its state', async () => {
    const table = await openUsers()
    expect(screen.getByRole('heading', { level: 1, name: 'Users' })).toBeTruthy()
    expect(within(table).getAllByRole('row')).toHaveLength(USERS.length + 1)
    expect(within(rowOf(table, 'demo.analyst1')).getByText('Active')).toBeTruthy()
    expect(within(rowOf(table, 'demo.analyst2')).getByText(/^Locked until \d\d:\d\d$/)).toBeTruthy()
    expect(within(rowOf(table, 'demo.auditor')).getByText('Turned off')).toBeTruthy()
    expect(within(rowOf(table, 'demo.reviewer2')).getByText('Not set up')).toBeTruthy()
    expect(within(rowOf(table, 'demo.analyst2')).getByRole('button', { name: 'Unlock' })).toBeTruthy()
    // The page shows its place in the menu.
    const nav = screen.getByRole('navigation', { name: 'Main menu' })
    expect(within(nav).getByRole('link', { name: 'Users' }).getAttribute('aria-current')).toBe('page')
  })

  it('adds a user and shows the one-time password once', async () => {
    const created = { ...USERS[1], id: 'a0000000-0000-0000-0000-000000000009', username: 'new.analyst',
      display_name: 'SYNTHETIC New', totp_enrolled: false, temporary_password: 'TEMP-pass-1234567890' }
    await openUsers({ 'POST /api/v1/users': [created, 201] })
    await userEvent.click(screen.getByRole('button', { name: 'Add a user' }))
    await userEvent.type(screen.getByLabelText('Name shown on screens'), 'SYNTHETIC New')
    await userEvent.type(screen.getByLabelText('User name'), 'new.analyst')
    await userEvent.selectOptions(screen.getByLabelText('Role'), 'reviewer')
    await userEvent.click(screen.getByRole('button', { name: 'Add user' }))
    expect(requests('POST', '/api/v1/users')).toEqual([
      { display_name: 'SYNTHETIC New', username: 'new.analyst', role: 'reviewer' }])
    const done = await screen.findByRole('status', { name: 'Result' })
    expect(done.textContent).toContain('new.analyst')
    expect(done.textContent).toContain('TEMP-pass-1234567890')
    expect(done.textContent).toContain('Shown only now')
    // The form is emptied for the next one; the password stays when the form is closed.
    expect((screen.getByLabelText('User name') as HTMLInputElement).value).toBe('')
    await userEvent.click(screen.getByRole('button', { name: 'Close' }))
    expect(screen.getByRole('status', { name: 'Result' }).textContent).toContain('TEMP-pass-1234567890')
  })

  it('a taken user name says so', async () => {
    await openUsers({ 'POST /api/v1/users': [{ detail: 'username_taken' }, 409] })
    await userEvent.click(screen.getByRole('button', { name: 'Add a user' }))
    await userEvent.type(screen.getByLabelText('Name shown on screens'), 'X')
    await userEvent.type(screen.getByLabelText('User name'), 'demo.admin')
    await userEvent.click(screen.getByRole('button', { name: 'Add user' }))
    expect((await screen.findByRole('alert')).textContent).toBe('This user name is already used. Choose another.')
  })

  it('a user name with spaces is refused before sending', async () => {
    await openUsers()
    await userEvent.click(screen.getByRole('button', { name: 'Add a user' }))
    await userEvent.type(screen.getByLabelText('Name shown on screens'), 'X')
    await userEvent.type(screen.getByLabelText('User name'), 'has space')
    await userEvent.click(screen.getByRole('button', { name: 'Add user' }))
    expect(requests('POST', '/api/v1/users')).toEqual([])
    expect((await screen.findByRole('alert')).textContent).toBe(
      'User name: 3 to 64 letters, digits, dots, dashes or underscores; no spaces.')
  })

  it('unlocks a locked account', async () => {
    const id = USERS[2].id
    const table = await openUsers({ [`PATCH /api/v1/users/${id}`]: [{ ...USERS[2], locked: false, locked_until: null }, 200] })
    await userEvent.click(within(rowOf(table, 'demo.analyst2')).getByRole('button', { name: 'Unlock' }))
    expect(requests('PATCH', `/api/v1/users/${id}`)).toEqual([{ unlock: true }])
    expect(await within(rowOf(table, 'demo.analyst2')).findByText('Active')).toBeTruthy()
  })

  it('Change: new role is saved after confirming', async () => {
    const id = USERS[1].id
    const table = await openUsers({ [`PATCH /api/v1/users/${id}`]: [{ ...USERS[1], role: 'reviewer' }, 200] })
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    await userEvent.click(within(rowOf(table, 'demo.analyst1')).getByRole('button', { name: 'Change' }))
    const panel = screen.getByRole('region', { name: 'Change SYNTHETIC Analyst One' })
    await userEvent.selectOptions(within(panel).getByLabelText('Role'), 'reviewer')
    await userEvent.click(within(panel).getByRole('button', { name: 'Save' }))
    expect(window.confirm).toHaveBeenCalled()
    expect(requests('PATCH', `/api/v1/users/${id}`)).toEqual([{ role: 'reviewer' }])
    expect(await within(rowOf(table, 'demo.analyst1')).findByText('Reviewer')).toBeTruthy()
  })

  it('turning an account off asks first and does nothing if the Admin says no', async () => {
    const id = USERS[1].id
    const table = await openUsers({ [`PATCH /api/v1/users/${id}`]: [{ ...USERS[1], is_active: false }, 200] })
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    await userEvent.click(within(rowOf(table, 'demo.analyst1')).getByRole('button', { name: 'Change' }))
    await userEvent.click(screen.getByRole('button', { name: 'Turn off' }))
    expect(requests('PATCH', `/api/v1/users/${id}`)).toEqual([])
  })

  it('reset code app', async () => {
    const id = USERS[1].id
    const table = await openUsers({ [`POST /api/v1/users/${id}/reset-totp`]: [{ ...USERS[1], totp_enrolled: false }, 200] })
    vi.spyOn(window, 'confirm').mockReturnValue(true)
    await userEvent.click(within(rowOf(table, 'demo.analyst1')).getByRole('button', { name: 'Change' }))
    await userEvent.click(screen.getByRole('button', { name: 'Reset code app' }))
    expect(requests('POST', `/api/v1/users/${id}/reset-totp`)).toHaveLength(1)
    expect(await within(rowOf(table, 'demo.analyst1')).findByText('Not set up')).toBeTruthy()
  })

  it('the Admin cannot turn off or demote their own account from the screen', async () => {
    const table = await openUsers()
    await userEvent.click(within(rowOf(table, 'demo.admin')).getByRole('button', { name: 'Change' }))
    const panel = screen.getByRole('region', { name: 'Change SYNTHETIC Admin' })
    expect(within(panel).queryByRole('button', { name: 'Turn off' })).toBeNull()
    expect((within(panel).getByLabelText('Role') as HTMLSelectElement).disabled).toBe(true)
  })

  it('one panel at a time: Change closes Add a user, and puts the cursor in the name box', async () => {
    const table = await openUsers()
    await userEvent.click(screen.getByRole('button', { name: 'Add a user' }))
    expect(screen.getByRole('region', { name: 'Add a user' })).toBeTruthy()
    await userEvent.click(within(rowOf(table, 'demo.analyst1')).getByRole('button', { name: 'Change' }))
    expect(screen.queryByRole('region', { name: 'Add a user' })).toBeNull()
    expect(document.activeElement).toBe(screen.getByLabelText('Name shown on screens'))
    await userEvent.click(screen.getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('region', { name: 'Change SYNTHETIC Analyst One' })).toBeNull()
    expect(screen.getByRole('button', { name: 'Add a user' })).toBeTruthy()
  })

  it('an Analyst who opens /users sees the Dashboard instead', async () => {
    serve(fetchMock, { 'GET /api/v1/auth/me': [ME_ANALYST, 200], 'GET /api/v1/health': [HEALTHY, 200] })
    render(<App />)
    expect(await screen.findByRole('heading', { level: 1, name: 'Dashboard' })).toBeTruthy()
    expect(requests('GET', '/api/v1/users')).toEqual([])
  })

  it('works in Tamil', async () => {
    await openUsers()
    await userEvent.click(screen.getByRole('button', { name: 'தமிழ்' }))
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('பயனர்கள்')
    expect(screen.getAllByText('செயலில்').length).toBeGreaterThan(0)
  })
})
