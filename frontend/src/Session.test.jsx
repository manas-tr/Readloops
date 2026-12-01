// @vitest-environment jsdom
import React from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { Session } from './Session.jsx'
import { api, postJson } from './api.js'
import { useRecorder } from './useRecorder.js'

vi.mock('./api.js', () => ({ api: vi.fn(), postJson: vi.fn() }))
vi.mock('./useRecorder.js', () => ({ useRecorder: vi.fn() }))
const passage = { id: 'en-practice-test', language: 'en', split: 'practice', title: 'A book', category: 'Daily life', text: 'Anna reads a book.', exercise: { question: 'Who reads?', options: ['Anna', 'Sam', 'Leo'] } }

beforeEach(() => {
  useRecorder.mockReturnValue({ blob: null, url: '', recording: false, pending: false, seconds: 0, error: '', notice: '', start: vi.fn(), stop: vi.fn(), chooseFile: vi.fn() })
})
afterEach(() => { cleanup(); vi.clearAllMocks() })

describe('complete reading session', () => {
  it('completes without recording or AI and reports one result', async () => {
    const onFinish = vi.fn()
    postJson.mockResolvedValue({ correct: true, answer: 0, explanation: 'Anna reads.' })
    render(<Session passage={passage} onFinish={onFinish} onLeave={vi.fn()} />)
    fireEvent.click(screen.getByRole('button', { name: 'Continue without transcription' }))
    fireEvent.click(screen.getByRole('button', { name: 'Continue without word comparison' }))
    expect(screen.getByRole('button', { name: 'Check answer' }).disabled).toBe(true)
    fireEvent.click(screen.getByLabelText('Anna'))
    fireEvent.click(screen.getByRole('button', { name: 'Check answer' }))
    await screen.findByText('That’s right.')
    fireEvent.click(screen.getByRole('button', { name: 'Finish session' }))
    expect(screen.getByText('Reading complete.')).toBeTruthy()
    expect(onFinish).toHaveBeenCalledTimes(1)
    expect(onFinish.mock.calls[0][0]).toMatchObject({ language: 'en', mode: 'manual', compared: false, exerciseCorrect: true })
    expect(api).not.toHaveBeenCalled()
  })

  it('allows editing and dismissing uncertain transcript differences', async () => {
    useRecorder.mockReturnValue({ ...useRecorder(), blob: new Blob(['audio']), url: 'blob:test' })
    api.mockResolvedValue({ text: 'Anna reads book.', audio_seconds: 3, processing_seconds: 1 })
    const comparison = { differences: [{ id: '2', kind: 'skipped', expected: 'a', heard: '', reference_index: 2 }], word_difference_rate: .25, notice: 'Possible text differences only.', normalization: 'Case ignored.' }
    postJson.mockResolvedValue(comparison)
    render(<Session passage={passage} onFinish={vi.fn()} onLeave={vi.fn()} />)
    fireEvent.click(screen.getByRole('button', { name: 'Transcribe recording' }))
    await screen.findByText('Review your reading')
    fireEvent.click(screen.getByRole('button', { name: 'Compare words' }))
    await screen.findByText('Possibly skipped')
    fireEvent.click(screen.getByLabelText('Dismiss suggestion'))
    expect(screen.getByText(/0 suggestions kept/)).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Your transcript'), { target: { value: 'Anna reads a book.' } })
    expect(screen.queryByText('Possibly skipped')).toBeNull()
    expect(screen.getByRole('button', { name: 'Compare words' })).toBeTruthy()
    expect(screen.getByText(/Transcript edited by you/)).toBeTruthy()
  })

  it('retains recorded audio and a retry control after transcription fails', async () => {
    useRecorder.mockReturnValue({ ...useRecorder(), blob: new Blob(['audio']), url: 'blob:test' })
    api.mockRejectedValue(new Error('Model is busy. Retry shortly.'))
    render(<Session passage={passage} onFinish={vi.fn()} onLeave={vi.fn()} />)
    fireEvent.click(screen.getByRole('button', { name: 'Transcribe recording' }))
    await screen.findByRole('alert')
    expect(screen.getByLabelText('Your recording').getAttribute('src')).toBe('blob:test')
    await waitFor(() => expect(screen.getByRole('button', { name: 'Transcribe recording' }).disabled).toBe(false))
  })

  it('clears old transcript and suggestions when audio is replaced', async () => {
    useRecorder.mockReturnValue({ ...useRecorder(), blob: new Blob(['first']), url: 'blob:first' })
    api.mockResolvedValue({ text: 'Anna reads book.', audio_seconds: 3, processing_seconds: 1 })
    const props = { passage, onFinish: vi.fn(), onLeave: vi.fn() }
    const { rerender } = render(<Session {...props} />)
    fireEvent.click(screen.getByRole('button', { name: 'Transcribe recording' }))
    await screen.findByText('Review your reading')
    expect(screen.getByLabelText('Your transcript').value).toBe('Anna reads book.')
    fireEvent.click(screen.getByRole('button', { name: 'Back to reading' }))
    useRecorder.mockReturnValue({ ...useRecorder(), blob: new Blob(['second']), url: 'blob:second' })
    rerender(<Session {...props} />)
    fireEvent.click(screen.getByRole('button', { name: 'Continue without transcription' }))
    expect(screen.getByLabelText('Optional: type the words you actually read').value).toBe('')
  })

  it('keeps Greek language attached to a manual comparison', async () => {
    postJson.mockResolvedValue({ differences: [], word_difference_rate: 0 })
    render(<Session passage={{ ...passage, id: 'el-practice-test', language: 'el' }} onFinish={vi.fn()} onLeave={vi.fn()} />)
    fireEvent.click(screen.getByRole('button', { name: 'Continue without transcription' }))
    const input = screen.getByLabelText('Optional: type the words you actually read')
    expect(input.getAttribute('lang')).toBe('el')
    fireEvent.change(input, { target: { value: 'Η Άννα διαβάζει.' } })
    fireEvent.click(screen.getByRole('button', { name: 'Compare words' }))
    await screen.findByText('No word differences found')
    expect(postJson.mock.calls[0][1]).toEqual({ passage_id: 'el-practice-test', transcript: 'Η Άννα διαβάζει.' })
  })
})
