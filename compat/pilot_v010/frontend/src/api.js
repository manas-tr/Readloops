// Every request stays on this origin. Vite forwards /api to local FastAPI.
export async function api(path, options = {}) {
  const { timeoutMs = 15000, signal, raw = false, ...request } = options
  const controller = new AbortController()
  const abort = () => controller.abort()
  if (signal?.aborted) controller.abort()
  signal?.addEventListener('abort', abort, { once: true })
  const timer = setTimeout(abort, timeoutMs)
  try {
    const response = await fetch(`/api${path}`, { ...request, signal: controller.signal })
    if (response.ok && raw) return await response.blob()
    const data = await response.json().catch(() => null)
    if (!response.ok) {
      const detail = typeof data?.detail === 'string' ? data.detail : 'The request could not be completed. Check your input and try again.'
      throw new Error(detail)
    }
    if (data === null) throw new Error('The backend returned an unreadable response. Please retry.')
    return data
  } catch (error) {
    if (controller.signal.aborted) throw new Error('The request was stopped or took too long. Your recording is still available to retry.')
    if (error instanceof TypeError) throw new Error('Cannot reach the backend. Start it in another terminal, then retry.')
    throw error
  } finally {
    clearTimeout(timer)
    signal?.removeEventListener('abort', abort)
  }
}

export function postJson(path, body, options) {
  return api(path, { ...options, method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
}
