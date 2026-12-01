// @vitest-environment jsdom
import React from 'react'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { App } from './App.jsx'
import { api } from './api.js'
vi.mock('./api.js', () => ({ api: vi.fn(), postJson: vi.fn() }))
afterEach(() => { cleanup(); vi.clearAllMocks() })

it('remembers evaluation exposure from saved sessions and separates languages', async () => {
  api.mockImplementation(path => {
    if (path === '/health') return Promise.resolve({ status: 'ok', speech: { ready: true } })
    if (path === '/benchmarks/latest') return Promise.resolve({ languages: [] })
    if (path.startsWith('/policy-report')) return Promise.resolve({ arms: [] })
    if (path.startsWith('/sessions?')) return Promise.resolve(path.includes('el') ? [{ id: 'seen', passage_id: 'el-evaluation', language: 'el', split: 'evaluation', status: 'deleted' }] : [])
    const language = path.includes('language=el') ? 'el' : 'en'
    const split = path.includes('evaluation') ? 'evaluation' : 'practice'
    return Promise.resolve([{ id: `${language}-${split}`, title: `${language} ${split}`, language, split, word_count: 30 }])
  })
  render(<App />)
  await screen.findByText('en practice')
  fireEvent.click(screen.getByRole('button', { name: /Ελληνικά/ }))
  await screen.findByText('el practice')
  expect(screen.queryByText('en practice')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Unseen check' }))
  await screen.findByText(/No unseen passages remain/)
  expect(screen.queryByText('el evaluation')).toBeNull()
})
