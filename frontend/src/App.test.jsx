// @vitest-environment jsdom
import React from 'react'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { App } from './App.jsx'
import { api } from './api.js'

vi.mock('./api.js', () => ({ api: vi.fn(), postJson: vi.fn() }))
afterEach(() => { cleanup(); vi.clearAllMocks() })

it('separates language catalogs and does not offer an opened evaluation passage again', async () => {
  api.mockImplementation(path => {
    if (path === '/health') return Promise.resolve({ status: 'ok', speech: { ready: true } })
    if (path.startsWith('/passages?')) {
      const language = path.includes('language=el') ? 'el' : 'en'
      const split = path.includes('evaluation') ? 'evaluation' : 'practice'
      return Promise.resolve([{ id: `${language}-${split}`, title: `${language} ${split}`, language, split, word_count: 30 }])
    }
    return Promise.resolve({ id: 'el-evaluation', title: 'el evaluation', text: 'Ένα βιβλίο.', language: 'el', split: 'evaluation', exercise: { question: 'Τι;', options: ['Ένα', 'Δύο', 'Τρία'] } })
  })
  render(<App />)
  await screen.findByText('en practice')
  fireEvent.click(screen.getByRole('button', { name: /Ελληνικά/ }))
  await screen.findByText('el practice')
  expect(screen.queryByText('en practice')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: 'Unseen check' }))
  await screen.findByText('el evaluation')
  fireEvent.click(screen.getAllByRole('button', { name: 'Read', exact: true }).find(button => !button.hasAttribute('aria-current')))
  await screen.findByRole('button', { name: 'Leave session' })
  fireEvent.click(screen.getByRole('button', { name: 'Leave session' }))
  fireEvent.click(screen.getByRole('button', { name: 'Discard session' }))
  await screen.findByText(/opened every unseen passage/)
  expect(screen.queryByText('el evaluation')).toBeNull()
})
