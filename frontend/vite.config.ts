import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig(({ mode }) => {
  // Read by this file only (no VITE_ prefix): it is never part of the built app.
  const backend = loadEnv(mode, process.cwd(), 'BACKEND_').BACKEND_PROXY_TARGET || 'http://127.0.0.1:8000'
  // The browser calls this server and it forwards /api to the backend: same origin, so no CORS setup is needed.
  const local = {
    host: '127.0.0.1',
    port: 5173,
    strictPort: true,
    proxy: { '/api': { target: backend } },
  }
  return {
    plugins: [react(), tailwindcss()],
    resolve: { tsconfigPaths: true },
    server: local,
    preview: local,
  }
})
