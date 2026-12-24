// Loads the app's TypeScript modules through Vite, so the tests need no extra packages.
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
  const server = await createServer({
    root: fileURLToPath(new URL('..', import.meta.url)),
    logLevel: 'error',
    appType: 'custom',
    server: { middlewareMode: true, hmr: false, ws: false, watch: null },
    optimizeDeps: { noDiscovery: true },
  })
  return { load: (path) => server.ssrLoadModule(path), close: () => server.close() }
}
