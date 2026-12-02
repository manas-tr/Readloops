// @vitest-environment jsdom
import { act, cleanup, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { useDraft, initialDraft } from './useDraft.js'
import { api } from './api.js'
vi.mock('./api.js', () => ({ api: vi.fn() }))
const draft = { step: 0, transcript: '', source: 'manual', compared: false, dismissed: [] }
const session = { id: 'draft-session', revision: 0, draft, status: 'active' }
beforeEach(() => localStorage.clear())
afterEach(() => { cleanup(); vi.resetAllMocks(); localStorage.clear() })

it('stores an unsaved draft immediately and restores it after a failed network save', async () => {
  api.mockRejectedValue(new Error('Offline'))
  const changed = { ...draft, transcript: 'Recover these words' }
  const { result, rerender } = renderHook(({ value }) => useDraft(session, value, true), { initialProps: { value: draft } })
  rerender({ value: changed })
  expect(initialDraft(session)).toEqual(changed)
  await act(async () => { await result.current.flush().catch(() => {}) })
  expect(result.current.error).toMatch(/Offline/)
  expect(initialDraft(session)).toEqual(changed)
})

it('retries a lost response with the same write ID, then clears the browser backup', async () => {
  const changed = { ...draft, transcript: 'Retry me' }
  api.mockRejectedValueOnce(new Error('Lost response')).mockImplementation(async (_, options) => ({ ...session, revision: 1, draft: JSON.parse(options.body).draft }))
  const { result } = renderHook(() => useDraft(session, changed, true))
  await act(async () => { await result.current.flush().catch(() => {}) })
  await act(async () => { await result.current.flush() })
  expect(JSON.parse(api.mock.calls[0][1].body).write_id).toBe(JSON.parse(api.mock.calls[1][1].body).write_id)
  expect(localStorage.getItem('readloops:draft:draft-session')).toBeNull()
  expect(result.current.status).toBe('Saved on this computer')
})

it('serializes edits made while an earlier save is in flight', async () => {
  let release
  api.mockImplementationOnce((_, options) => new Promise(resolve => { release = () => resolve({ ...session, revision: 1, draft: JSON.parse(options.body).draft }) })).mockImplementation(async (_, options) => ({ ...session, revision: 2, draft: JSON.parse(options.body).draft }))
  const first = { ...draft, transcript: 'First' }
  const second = { ...draft, transcript: 'Second' }
  const { result, rerender } = renderHook(({ value }) => useDraft(session, value, true), { initialProps: { value: first } })
  let saving
  act(() => { saving = result.current.flush() })
  rerender({ value: second })
  await act(async () => { release(); await saving })
  expect(JSON.parse(api.mock.calls[1][1].body).revision).toBe(1)
  expect(JSON.parse(api.mock.calls[1][1].body).draft.transcript).toBe('Second')
})

it('preserves a conflicting browser draft instead of silently overwriting newer server data', async () => {
  localStorage.setItem('readloops:draft:draft-session', JSON.stringify({ revision: 0, write_id: 'old-write', draft: { ...draft, transcript: 'Unsaved old tab' } }))
  const newer = { ...session, revision: 2, last_write_id: 'other-write', draft: { ...draft, transcript: 'New server text' } }
  const { result } = renderHook(() => useDraft(newer, initialDraft(newer), true))
  expect(result.current.conflict.transcript).toBe('Unsaved old tab')
  await act(async () => { await result.current.flush().catch(() => {}) })
  expect(api).not.toHaveBeenCalled()
  expect(localStorage.getItem('readloops:draft:draft-session')).toContain('Unsaved old tab')
  act(() => result.current.useSaved())
  expect(result.current.conflict).toBeNull()
})

it('replays an unacknowledged save before sending edits made after a lost response', async () => {
  const first = { ...draft, transcript: 'First' }
  const second = { ...draft, transcript: 'More words after the connection dropped' }
  api.mockRejectedValueOnce(new Error('Response lost')).mockImplementation(async (_, options) => {
    const body = JSON.parse(options.body)
    return { ...session, revision: body.revision + 1, draft: body.draft, last_write_id: body.write_id }
  })
  const { result, rerender } = renderHook(({ value }) => useDraft(session, value, true), { initialProps: { value: first } })
  await act(async () => { await result.current.flush().catch(() => {}) })
  rerender({ value: second })
  await act(async () => { await result.current.flush() })
  const requests = api.mock.calls.map(([, options]) => JSON.parse(options.body))
  expect(requests[1]).toEqual(requests[0])
  expect(requests[2].revision).toBe(1)
  expect(requests[2].draft.transcript).toBe(second.transcript)
  expect(localStorage.getItem('readloops:draft:draft-session')).toBeNull()
})

it('recovers newer local edits when the server confirms an earlier lost response on reload', () => {
  const first = { ...draft, transcript: 'Saved first' }
  const second = { ...draft, transcript: 'Still unsaved second' }
  localStorage.setItem('readloops:draft:draft-session', JSON.stringify({ revision: 0, write_id: 'second', draft: second, pending_write: { revision: 0, write_id: 'first', draft: first } }))
  const recovered = { ...session, revision: 1, last_write_id: 'first', draft: first }
  expect(initialDraft(recovered)).toEqual(second)
  const { result } = renderHook(() => useDraft(recovered, initialDraft(recovered), true))
  expect(result.current.conflict).toBeNull()
})

it('stops after one mismatched acknowledgement from an outdated backend and retains recovery data', async () => {
  const reviewed = { ...draft, transcript: 'Checked words', source: 'speech', transcript_reviewed: true }
  api.mockResolvedValue({ ...session, revision: 1, draft: { ...reviewed, transcript_reviewed: false } })
  const { result } = renderHook(() => useDraft(session, reviewed, true))
  await act(async () => { await result.current.flush().catch(() => {}) })
  expect(api).toHaveBeenCalledTimes(1)
  expect(result.current.error).toMatch(/Restart the backend/)
  expect(initialDraft(session).transcript_reviewed).toBe(true)
})
