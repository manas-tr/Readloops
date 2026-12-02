// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, renderHook, act } from '@testing-library/react'
import { Session } from './Session.jsx'
import { useInferenceJob } from './useInferenceJob.js'
import { api } from './api.js'
import { useRecorder } from './useRecorder.js'

const mocks = vi.hoisted(() => ({ flush: vi.fn(), adopt: vi.fn() }))
vi.mock('./api.js', () => ({ api: vi.fn(), postJson: vi.fn() }))
vi.mock('./useRecorder.js', () => ({ useRecorder: vi.fn() }))
vi.mock('./useDraft.js', () => ({ initialDraft: row => row.draft, useDraft: () => ({ status: 'Saved', flush: mocks.flush, adopt: mocks.adopt, getRevision: () => 1 }) }))
const passage = { id: 'en-practice-test', language: 'en', split: 'practice', title: 'Test', text: 'Anna reads.', exercise: { question: 'Who?', options: ['Anna', 'Sam', 'Lee'] } }
const saved = { id: 'test-session', revision: 1, has_audio: true, status: 'active', draft: { step: 1, transcript: 'My corrected words.', source: 'speech-edited', transcript_reviewed: true, compared: false, dismissed: [] } }
const completed = { id: 'test-job', state: 'completed', result: { text: 'A machine transcript.', language: 'en', warnings: [], processing_seconds: 1, audio_seconds: 1 } }

beforeEach(() => {
  mocks.flush.mockResolvedValue(undefined)
  useRecorder.mockReturnValue({ blob: null, url: '', recording: false, pending: false, seconds: 0, chooseFile: vi.fn() })
  api.mockImplementation(path => Promise.resolve(path.endsWith('/jobs') ? [completed] : new Blob(['audio'])))
})
afterEach(() => { cleanup(); vi.resetAllMocks(); vi.useRealTimers() })

it('reconnects to completed inference without overwriting a corrected draft', async () => {
  render(<Session passage={passage} savedSession={saved} onFinish={vi.fn()} onLeave={vi.fn()} />)
  await screen.findByRole('button', { name: 'Use saved transcript' })
  expect(screen.getByLabelText('Your transcript').value).toBe('My corrected words.')
  expect(mocks.flush).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: 'Use saved transcript' }))
  await waitFor(() => expect(screen.getByLabelText('Your transcript').value).toBe('A machine transcript.'))
  expect(mocks.flush).toHaveBeenCalledWith(expect.objectContaining({ source: 'speech', transcript_reviewed: false }))
  expect(screen.getByRole('button', { name: 'Compare words' }).disabled).toBe(true)
})

it('retains corrected text when saving the recovered transcript fails', async () => {
  mocks.flush.mockRejectedValue(new Error('Database unavailable'))
  render(<Session passage={passage} savedSession={saved} onFinish={vi.fn()} onLeave={vi.fn()} />)
  fireEvent.click(await screen.findByRole('button', { name: 'Use saved transcript' }))
  await screen.findByText('Database unavailable')
  expect(screen.getByLabelText('Your transcript').value).toBe('My corrected words.')
})

it('cancels the durable job, not only the browser request', async () => {
  let job = { id: 'running-job', state: 'running', result: null }
  api.mockImplementation(path => {
    if (path.endsWith('/cancel')) { job = { ...job, state: 'cancelled' }; return Promise.resolve(job) }
    return Promise.resolve(path.endsWith('/jobs') ? [job] : new Blob(['audio']))
  })
  render(<Session passage={passage} savedSession={saved} onFinish={vi.fn()} onLeave={vi.fn()} />)
  fireEvent.click(await screen.findByRole('button', { name: 'Cancel transcription' }))
  await screen.findByText('Transcription: cancelled')
  expect(api).toHaveBeenCalledWith('/jobs/running-job/cancel', { method: 'POST' })
})

it('leaves a server job running when a component unmounts', async () => {
  api.mockResolvedValue([{ id: 'running-job', state: 'running' }])
  const { result, unmount } = renderHook(() => useInferenceJob('session', true))
  await waitFor(() => expect(result.current.job?.state).toBe('running'))
  unmount()
  expect(api.mock.calls.some(([path]) => path.endsWith('/cancel'))).toBe(false)
})
