// @vitest-environment jsdom
import { act, cleanup, renderHook } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { useDraft, initialDraft, clearDraft } from './useDraft.js'
import { api } from './api.js'
vi.mock('./api.js', () => ({ api: vi.fn() }))
afterEach(() => { cleanup(); sessionStorage.clear(); localStorage.clear(); vi.resetAllMocks() })

it('keeps pending pilot text in tab storage without writing persistent local storage', async () => {
  const draft = { step: 1, transcript: '', source: 'manual', compared: false, dismissed: [] }
  const session = { id: 'pilot-only', revision: 0, draft, status: 'active' }
  const changed = { ...draft, transcript: 'Private pilot words' }
  api.mockRejectedValue(new Error('Offline'))
  const { result } = renderHook(() => useDraft(session, changed, true, sessionStorage))
  await act(async () => { await result.current.flush().catch(() => {}) })
  expect(localStorage.getItem('readloops:draft:pilot-only')).toBeNull()
  expect(initialDraft(session, sessionStorage).transcript).toBe(changed.transcript)
  expect(result.current.error).toMatch(/only in this tab/)
  clearDraft(session.id, sessionStorage)
  expect(sessionStorage.getItem('readloops:draft:pilot-only')).toBeNull()
})
