// @vitest-environment jsdom
import { act, cleanup, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { useRecorder, MAX_BYTES } from './useRecorder.js'

let getUserMedia
let track
class FakeRecorder {
  static isTypeSupported() { return true }
  constructor() { this.state = 'inactive'; this.mimeType = 'audio/webm' }
  start() { this.state = 'recording' }
  stop() { this.state = 'inactive'; this.ondataavailable?.({ data: new Blob(['audio']) }); this.onstop?.() }
}
beforeEach(() => {
  track = { stop: vi.fn() }
  getUserMedia = vi.fn().mockResolvedValue({ getTracks: () => [track] })
  Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: { getUserMedia } })
  vi.stubGlobal('MediaRecorder', FakeRecorder)
  URL.createObjectURL = vi.fn(() => 'blob:recording')
  URL.revokeObjectURL = vi.fn()
})
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.useRealTimers() })

it('requests permission only on start, releases tracks on stop, and revokes playback URLs', async () => {
  const { result, unmount } = renderHook(() => useRecorder())
  expect(getUserMedia).not.toHaveBeenCalled()
  await act(() => result.current.start())
  expect(result.current.recording).toBe(true)
  act(() => result.current.stop())
  expect(result.current.blob.size).toBeGreaterThan(0)
  expect(result.current.recording).toBe(false)
  expect(track.stop).toHaveBeenCalled()
  unmount()
  expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:recording')
})

it('closes a late permission response after the session unmounts', async () => {
  let resolve
  getUserMedia.mockReturnValue(new Promise(done => { resolve = done }))
  const { result, unmount } = renderHook(() => useRecorder())
  let pending
  act(() => { pending = result.current.start() })
  unmount()
  await act(async () => { resolve({ getTracks: () => [track] }); await pending })
  expect(track.stop).toHaveBeenCalled()
})

it('explains permission denial and preserves existing audio after an oversize upload', async () => {
  getUserMedia.mockRejectedValue(Object.assign(new Error('denied'), { name: 'NotAllowedError' }))
  const { result } = renderHook(() => useRecorder())
  await act(() => result.current.start())
  expect(result.current.error).toMatch(/permission was denied/)
  const small = new File(['audio'], 'reading.wav')
  act(() => result.current.chooseFile(small))
  act(() => result.current.chooseFile({ size: MAX_BYTES + 1 }))
  expect(result.current.blob).toBe(small)
  expect(result.current.error).toMatch(/12 MB/)
})

it('stops recording automatically at the duration limit', async () => {
  vi.useFakeTimers()
  const { result } = renderHook(() => useRecorder())
  await act(() => result.current.start())
  act(() => vi.advanceTimersByTime(120000))
  expect(result.current.recording).toBe(false)
  expect(track.stop).toHaveBeenCalled()
  expect(result.current.notice).toMatch(/limit/)
})
