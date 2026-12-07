import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ImagePreferences } from './ImagePreferences'
import { IMAGE_TIMEOUT_MS } from '../api/images'
import { sessionStore } from '../utils/session'
import type { ImageAnalysis } from '../types/travel'

const version = '2026-12-07T10:00:00Z'
const result: ImageAnalysis = { conversation_id: 1, conversation_updated_at: version, description: 'Un giardino con sentieri.',
  activity_categories: ['nature'], qualitative_preferences: ['giardini tranquilli'], uncertainties: ['Disponibilità non verificata.'], travel_relevant: true }
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })
function deferred<T>() { let resolve!: (value: T) => void; const promise = new Promise<T>(done => { resolve = done }); return { promise, resolve } }
beforeEach(() => {
  URL.createObjectURL = vi.fn(() => 'blob:local-image')
  URL.revokeObjectURL = vi.fn()
})
function setup(disabled = false) {
  const fetcher = vi.fn<(url: string, init: RequestInit) => Promise<Response>>(async () => json(result))
  vi.stubGlobal('fetch', fetcher)
  sessionStore.set({ accessToken: 'image-test-token', expiresAt: Date.now() + 3_600_000 }, 'login')
  const confirm = vi.fn<(message: string) => Promise<void>>(async () => {})
  const view = render(<ImagePreferences id={1} version={version} disabled={disabled} onConfirm={confirm} />)
  return { fetcher, confirm, ...view }
}
async function select(name = 'private.png', type = 'image/png') {
  await userEvent.upload(screen.getByLabelText('Allega un’immagine'), new File(['pixels'], name, { type }))
}
async function analyzed() {
  await select()
  await userEvent.click(screen.getByRole('button', { name: 'Analizza immagine' }))
  await screen.findByRole('heading', { name: 'Suggerimenti dall’immagine' })
}

describe('reviewing image preferences', () => {
  it('opens the hidden file picker from the custom button using the keyboard', async () => {
    setup()
    const picker = screen.getByLabelText('Allega un’immagine')
    const click = vi.spyOn(picker, 'click')
    expect(picker).toHaveAttribute('hidden')
    const button = screen.getByRole('button', { name: 'Scegli immagine' })
    expect(button).toHaveAccessibleDescription(/JPEG.*4 MB.*provider AI esterno/)
    const user = userEvent.setup()
    await user.tab()
    expect(button).toHaveFocus()
    await user.keyboard('{Enter}')
    expect(click).toHaveBeenCalledTimes(1)
  })
  it('accepts a dropped image without uploading automatically and keeps drag feedback across children', () => {
    const { fetcher } = setup()
    const zone = screen.getByRole('group', { name: 'Caricamento immagine' })
    const dataTransfer = { types: ['Files'], files: [new File(['pixels'], 'paesaggio.png', { type: 'image/png' })] }
    fireEvent.dragEnter(zone, { dataTransfer })
    expect(zone).toHaveClass('is-dragging')
    const child = screen.getByText('Trascina qui oppure scegli dal dispositivo')
    fireEvent.dragEnter(child, { dataTransfer })
    fireEvent.dragLeave(child, { dataTransfer })
    expect(zone).toHaveClass('is-dragging')
    fireEvent.drop(zone, { dataTransfer })
    expect(zone).not.toHaveClass('is-dragging')
    expect(screen.getByRole('img')).toHaveAttribute('src', 'blob:local-image')
    expect(screen.getByText('paesaggio.png')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Analizza immagine' })).toBeEnabled()
    expect(fetcher).not.toHaveBeenCalled()
  })
  it('rejects multiple dropped files rather than silently selecting one', () => {
    const { fetcher } = setup()
    const image = new File(['pixels'], 'travel.png', { type: 'image/png' })
    fireEvent.drop(screen.getByRole('group', { name: 'Caricamento immagine' }), { dataTransfer: { files: [image, image] } })
    expect(screen.getByRole('alert')).toHaveTextContent('una sola immagine')
    expect(URL.createObjectURL).not.toHaveBeenCalled()
    expect(fetcher).not.toHaveBeenCalled()
  })
  it('applies the existing format validation to dropped files', () => {
    const { fetcher } = setup()
    fireEvent.drop(screen.getByRole('group', { name: 'Caricamento immagine' }), {
      dataTransfer: { files: [new File(['text'], 'note.txt', { type: 'text/plain' })] },
    })
    expect(screen.getByRole('alert')).toHaveTextContent('JPEG o PNG')
    expect(URL.createObjectURL).not.toHaveBeenCalled()
    expect(fetcher).not.toHaveBeenCalled()
  })
  it('blocks choosing and dropping images while the conversation is locked', () => {
    const { fetcher } = setup(true)
    const zone = screen.getByRole('group', { name: 'Caricamento immagine' })
    const dataTransfer = { types: ['Files'], files: [new File(['pixels'], 'travel.png', { type: 'image/png' })] }
    expect(screen.getByRole('button', { name: 'Scegli immagine' })).toBeDisabled()
    fireEvent.dragEnter(zone, { dataTransfer })
    fireEvent.drop(zone, { dataTransfer })
    expect(zone).not.toHaveClass('is-dragging')
    expect(screen.queryByRole('img')).not.toBeInTheDocument()
    expect(URL.createObjectURL).not.toHaveBeenCalled()
    expect(fetcher).not.toHaveBeenCalled()
  })
  it('discloses external processing, previews locally and revokes URLs on removal and unmount', async () => {
    const { fetcher, unmount } = setup()
    expect(screen.getByText(/provider AI esterno/)).toHaveTextContent('Non caricare dati personali')
    await select()
    expect(screen.getByRole('img')).toHaveAttribute('src', 'blob:local-image')
    expect(fetcher).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Rimuovi immagine' }))
    expect(screen.queryByRole('img')).not.toBeInTheDocument()
    expect(URL.revokeObjectURL).toHaveBeenCalledTimes(1)
    await select('second.jpg', 'image/jpeg')
    unmount()
    expect(URL.revokeObjectURL).toHaveBeenCalledTimes(2)
  })
  it('uses authenticated multipart without a JSON Content-Type and never submits preferences automatically', async () => {
    const { fetcher, confirm } = setup()
    await analyzed()
    const [url, init] = fetcher.mock.calls[0]!
    expect(url).toBe('/api/v1/conversations/1/images/analyze')
    expect(init.body).toBeInstanceOf(FormData)
    expect((init.body as FormData).get('image')).toBeInstanceOf(File)
    expect(new Headers(init.headers).get('Content-Type')).toBeNull()
    expect(new Headers(init.headers).get('Authorization')).toBe('Bearer image-test-token')
    expect(screen.getByRole('textbox')).toHaveValue('natura; giardini tranquilli')
    expect(screen.getByText('Disponibilità non verificata.')).toBeVisible()
    expect(confirm).not.toHaveBeenCalled()
  })
  it('allows editing and confirms exactly one normal additive text message', async () => {
    const { confirm } = setup()
    await analyzed()
    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'laboratori di cucina' } })
    const button = screen.getByRole('button', { name: 'Conferma preferenze' })
    act(() => { fireEvent.click(button); fireEvent.click(button) })
    await waitFor(() => expect(confirm).toHaveBeenCalledTimes(1))
    expect(confirm.mock.calls[0]![0]).toContain('conservando quelli già espressi')
    expect(confirm.mock.calls[0]![0]).toContain('laboratori di cucina')
    expect(confirm.mock.calls[0]![0]).not.toMatch(/base64|giardini tranquilli|Un giardino|private.png/)
    expect(screen.queryByRole('img')).not.toBeInTheDocument()
    expect(URL.revokeObjectURL).toHaveBeenCalled()
  })
  it('discards suggestions without creating a message', async () => {
    const { confirm } = setup()
    await analyzed()
    await userEvent.click(screen.getByRole('button', { name: 'Scarta suggerimenti' }))
    expect(confirm).not.toHaveBeenCalled()
    expect(screen.queryByRole('heading', { name: 'Suggerimenti dall’immagine' })).not.toBeInTheDocument()
  })
  it('rejects large files locally and relies on server validation for actual content', async () => {
    const { fetcher } = setup()
    const file = new File(['x'], 'large.png', { type: 'image/png' })
    Object.defineProperty(file, 'size', { value: 4 * 1024 * 1024 + 1 })
    fireEvent.change(screen.getByLabelText('Allega un’immagine'), { target: { files: [file] } })
    expect(screen.getByRole('alert')).toHaveTextContent('massimo 4 MB')
    expect(fetcher).not.toHaveBeenCalled()
  })
  it('aborts removed attachments and ignores their late result', async () => {
    const { fetcher, confirm } = setup()
    const late = deferred<Response>()
    fetcher.mockReturnValue(late.promise)
    await select(); await userEvent.click(screen.getByRole('button', { name: 'Analizza immagine' }))
    expect(screen.getByRole('status')).toHaveTextContent('Analisi dell’immagine')
    const signal = fetcher.mock.calls[0]![1].signal!
    await userEvent.click(screen.getByRole('button', { name: 'Rimuovi immagine' }))
    expect(signal.aborted).toBe(true)
    await act(async () => late.resolve(json(result)))
    expect(screen.queryByRole('heading', { name: 'Suggerimenti dall’immagine' })).not.toBeInTheDocument()
    expect(confirm).not.toHaveBeenCalled()
  })
  it('disables attachment when conversation state is locked', () => {
    setup(true)
    expect(screen.getByLabelText('Allega un’immagine')).toBeDisabled()
  })
  it.each([413, 415, 422, 429, 409, 502, 503, 504])('handles HTTP %s safely with a retry', async status => {
    const { fetcher, confirm } = setup()
    fetcher.mockResolvedValueOnce(json({ detail: 'PRIVATE_PROVIDER_TOKEN' }, status))
    await select(); await userEvent.click(screen.getByRole('button', { name: 'Analizza immagine' }))
    expect(await screen.findByRole('alert')).not.toHaveTextContent('PRIVATE_PROVIDER_TOKEN')
    expect(confirm).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Analizza immagine' }))
    expect(await screen.findByRole('heading', { name: 'Suggerimenti dall’immagine' })).toBeVisible()
  })
  it('handles the real client timeout without exposing a late response', async () => {
    const { fetcher } = setup()
    fetcher.mockImplementation(async (_url, init) => new Promise((_resolve, reject) => {
      init.signal!.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')))
    }))
    await select()
    vi.useFakeTimers()
    fireEvent.click(screen.getByRole('button', { name: 'Analizza immagine' }))
    await act(async () => { await vi.advanceTimersByTimeAsync(IMAGE_TIMEOUT_MS + 1) })
    expect(screen.getByRole('alert')).toHaveTextContent('Analisi scaduta')
  })
  it('shows a non-travel result without a confirmation action', async () => {
    const { fetcher, confirm } = setup()
    fetcher.mockResolvedValue(json({ ...result, travel_relevant: false, activity_categories: [], qualitative_preferences: [] }))
    await analyzed()
    expect(screen.getByText(/Immagine non pertinente/)).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Conferma preferenze' })).not.toBeInTheDocument()
    expect(confirm).not.toHaveBeenCalled()
  })
  it.each([{ conversation_id: 2 }, { conversation_updated_at: '2026-12-08T10:00:00Z' }])('ignores mismatched or stale analysis %j', async changes => {
    const { fetcher } = setup()
    fetcher.mockResolvedValue(json({ ...result, ...changes }))
    await select(); await userEvent.click(screen.getByRole('button', { name: 'Analizza immagine' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Analisi obsoleta')
    expect(screen.queryByRole('button', { name: 'Conferma preferenze' })).not.toBeInTheDocument()
  })
  it('renders model text as text rather than markup', async () => {
    const { fetcher } = setup()
    fetcher.mockResolvedValue(json({ ...result, description: '<script>printSecrets()</script>' }))
    await analyzed()
    expect(screen.getByText('<script>printSecrets()</script>')).toBeVisible()
    expect(document.querySelector('script')).toBeNull()
  })
})
