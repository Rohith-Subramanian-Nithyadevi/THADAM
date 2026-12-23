// F25: the bundle verifier screen. A changed file is named. SYNTHETIC answers.
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import i18n from '../i18n'
import VerifyPage from '../pages/VerifyPage'

const fetchMock = vi.fn()
beforeEach(async () => { vi.stubGlobal('fetch', fetchMock); await i18n.changeLanguage('en') })
afterEach(() => { cleanup(); fetchMock.mockReset(); vi.unstubAllGlobals() })

const pick = () => {
  const file = new File([new Uint8Array([80, 75, 3, 4])], 'bundle.zip', { type: 'application/zip' })
  fireEvent.change(screen.getByLabelText('Evidence file (ZIP)'), { target: { files: [file] } })
}

it('names the file that was changed', async () => {
  fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({ valid: false, files_checked: 9, bundle_id: 3, manifest_sha256: 'ab',
    problems: [{ file: 'files/screenshot.png', problem: 'SHA-256 does not match the manifest' }] }), { status: 200 }))
  render(<VerifyPage onSessionEnded={() => undefined} />)
  pick()
  fireEvent.click(screen.getByRole('button', { name: 'Check this file' }))
  const alert = await screen.findByRole('alert')
  expect(alert.textContent).toContain('Changed. Problems found: 1.')
  expect(alert.textContent).toContain('files/screenshot.png')
  const [url, init] = fetchMock.mock.calls[0]
  expect(url).toBe('/api/v1/evidence-bundles/verify-file')
  expect((init as RequestInit).headers).toMatchObject({ 'X-Requested-With': 'thadam' })
})

it('says plainly when nothing was changed, and asks for a file first', async () => {
  render(<VerifyPage onSessionEnded={() => undefined} />)
  fireEvent.click(screen.getByRole('button', { name: 'Check this file' }))
  expect((await screen.findByRole('alert')).textContent).toBe('Choose an evidence file first.')
  fetchMock.mockResolvedValueOnce(new Response(JSON.stringify({ valid: true, files_checked: 9, bundle_id: 3, manifest_sha256: 'ab', problems: [] }), { status: 200 }))
  pick()
  fireEvent.click(screen.getByRole('button', { name: 'Check this file' }))
  expect((await screen.findByRole('status')).textContent).toContain('all 9 files match evidence file 3')
})
