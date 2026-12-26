// Runs the application in the installed Edge, Chrome or Chromium (or the one in BROWSER_PATH), so the tests need no extra packages.
import { spawn } from 'node:child_process'
import { existsSync, mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

export const browserPath = [
  process.env.BROWSER_PATH,
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
  '/usr/bin/google-chrome', '/usr/bin/chromium', '/usr/bin/chromium-browser',
].find((path) => path && existsSync(path))

export const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms))

/** One page of the running application, with real mouse and keyboard input. */
export async function openApp() {
  const folder = mkdtempSync(join(tmpdir(), 'imedora-browser-tests-'))
  process.env.BACKEND_PROXY_TARGET = 'http://127.0.0.1:9' // closed: these tests never reach a backend
  const server = await createServer({
    cacheDir: join(folder, 'vite'),
    root: fileURLToPath(new URL('..', import.meta.url)),
    logLevel: 'silent',
    server: { port: 0, strictPort: false, hmr: false, watch: null },
  })
  await server.listen()
  const origin = `http://127.0.0.1:${server.httpServer.address().port}`
  const profile = join(folder, 'profile')
  const child = spawn(browserPath, ['--headless=new', '--remote-debugging-port=0', `--user-data-dir=${profile}`, '--no-first-run', 'about:blank'], { stdio: 'ignore' })
  const exited = new Promise((resolve) => child.once('exit', resolve))
  let socket
  const close = async () => {
    if (socket) socket.send(JSON.stringify({ id: 0, method: 'Browser.close' }))
    else child.kill()
    await Promise.race([exited, wait(5000)])
    await server.close()
    try { rmSync(folder, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 }) } catch { /* a temporary folder */ }
  }
  try {
    const portFile = join(profile, 'DevToolsActivePort')
    const address = () => existsSync(portFile) ? readFileSync(portFile, 'utf8').trim().split('\n') : []
    for (let i = 0; i < 150 && address().length < 2; i++) await wait(100)
    const [port, path] = address()
    const connection = new WebSocket(`ws://127.0.0.1:${port}${path}`)
    await new Promise((resolve, reject) => { connection.onopen = resolve; connection.onerror = reject })
    socket = connection
    let id = 0
    const pending = new Map()
    socket.onmessage = ({ data }) => {
      const answer = JSON.parse(data)
      const waiting = pending.get(answer.id)
      if (!waiting) return
      pending.delete(answer.id)
      if (answer.error) waiting.reject(new Error(answer.error.message))
      else waiting.resolve(answer.result)
    }
    const send = (method, params = {}, sessionId) => new Promise((resolve, reject) => {
      pending.set(++id, { resolve, reject })
      socket.send(JSON.stringify({ id, method, params, sessionId }))
    })
    const { targetId } = await send('Target.createTarget', { url: 'about:blank' })
    const { sessionId } = await send('Target.attachToTarget', { targetId, flatten: true })
    const page = (method, params) => send(method, params, sessionId)
    await page('Page.enable')
    const run = async (task, ...values) => {
      const { result, exceptionDetails } = await page('Runtime.evaluate', { expression: `(${task})(...${JSON.stringify(values)})`, awaitPromise: true, returnByValue: true })
      if (exceptionDetails) throw new Error(exceptionDetails.exception?.description ?? exceptionDetails.text)
      return result.value
    }
    const until = async (task, ...values) => {
      for (const end = Date.now() + 30000; ;) {
        const value = await run(task, ...values).catch(() => null) // the page may be loading
        if (value) return value
        if (Date.now() > end) throw new Error(`Never happened: ${task}`)
        await wait(50)
      }
    }
    return {
      close, run, until,
      size: (width, height = 900) => page('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: 1, mobile: width < 800 }),
      open: async (path) => {
        await run(() => { window.leaving = true })
        await page('Page.navigate', { url: origin + path })
        await until(() => !window.leaving && document.querySelector('.language-switcher') !== null)
      },
      reload: async () => {
        await run(() => { window.leaving = true })
        await page('Page.reload')
        await until(() => !window.leaving && document.querySelector('.language-switcher') !== null)
      },
      click: async (selector) => {
        const { x, y } = await run((s) => { const box = document.querySelector(s).getBoundingClientRect(); return { x: box.x + box.width / 2, y: box.y + box.height / 2 } }, selector)
        await page('Input.dispatchMouseEvent', { type: 'mouseMoved', x, y })
        for (const type of ['mousePressed', 'mouseReleased']) await page('Input.dispatchMouseEvent', { type, x, y, button: 'left', clickCount: 1 })
      },
      press: async (key, code) => {
        for (const type of ['keyDown', 'keyUp']) await page('Input.dispatchKeyEvent', { type, key, code: key, windowsVirtualKeyCode: code, ...(key === 'Enter' && type === 'keyDown' ? { text: '\r' } : {}) })
      },
    }
  } catch (error) {
    await close()
    throw error
  }
}
