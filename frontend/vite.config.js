import { defineConfig } from 'vite'

// The browser talks to Vite. Vite forwards API requests to local FastAPI.
export default defineConfig({
  test: { include: ['src/**/*.test.{js,jsx}'] },
  server: {
    port: 5173,
    strictPort: true,
    proxy: { '/api': { target: 'http://127.0.0.1:8000' } },
  },
})
