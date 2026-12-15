import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { PRODUCT_NAME } from './src/branding.ts'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'STUDIO_')
  const api = env.STUDIO_API_ORIGIN || process.env.STUDIO_API_ORIGIN || 'http://127.0.0.1:8000'
  const port = Number(env.STUDIO_WEB_PORT || process.env.STUDIO_WEB_PORT || 5173)
  const server = { host: '127.0.0.1', port, strictPort: true, proxy: { '/api': { target: api } } }
  return {
    plugins: [
      tailwindcss(),
      react(),
      {
        name: 'studio-product-title',
        transformIndexHtml(html) {
          const title = PRODUCT_NAME.replaceAll('&', '&amp;').replaceAll('<', '&lt;')
          return html.replace('<title>__PRODUCT_NAME__</title>', () => `<title>${title}</title>`)
        },
      },
    ],
    server,
    preview: server,
  }
})
