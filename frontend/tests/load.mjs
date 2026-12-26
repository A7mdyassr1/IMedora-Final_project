// Loads the app's TypeScript modules through Vite, so the tests need no extra packages.
import { mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

export function memoryStorage() {
  const map = new Map()
  return {
    get length() { return map.size },
    key: (index) => [...map.keys()][index] ?? null,
    getItem: (key) => map.get(key) ?? null,
    setItem: (key, value) => { map.set(key, String(value)) },
    removeItem: (key) => { map.delete(key) },
  }
}

export async function startLoader() {
  Object.defineProperty(globalThis, 'sessionStorage', { value: memoryStorage(), configurable: true })
  // Node runs the test files side by side, each with a Vite of its own. Sharing node_modules/.vite, they would replace
  // each other's files (EPERM on Windows, then a hang), and those of a development server that is running.
  const cacheDir = mkdtempSync(join(tmpdir(), 'imedora-web-tests-'))
  const clean = () => rmSync(cacheDir, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 })
  const server = await createServer({
    cacheDir,
    root: fileURLToPath(new URL('..', import.meta.url)),
    logLevel: 'error',
    appType: 'custom',
    server: { middlewareMode: true, hmr: false, ws: false, watch: null },
    optimizeDeps: { noDiscovery: true },
  }).catch((error) => { clean(); throw error })
  return { load: (path) => server.ssrLoadModule(path), close: async () => { try { await server.close() } finally { clean() } } }
}
