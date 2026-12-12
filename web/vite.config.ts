import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'STUDIO_')
  const api = env.STUDIO_API_ORIGIN || process.env.STUDIO_API_ORIGIN || 'http://127.0.0.1:8000'
  const port = Number(env.STUDIO_WEB_PORT || process.env.STUDIO_WEB_PORT || 5173)
  const server = { host: '127.0.0.1', port, strictPort: true, proxy: { '/api': { target: api } } }
  return {
    plugins: [react()],
    server,
    preview: server,
  }
})
