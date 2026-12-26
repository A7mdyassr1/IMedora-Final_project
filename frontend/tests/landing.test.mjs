import assert from 'node:assert/strict'
import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { after, before, test } from 'node:test'
import postcss from 'postcss' // comes with Vite
import { createElement } from 'react'
import { prerender } from 'react-dom/static'
import { memoryStorage, startLoader } from './load.mjs'

const folder = fileURLToPath(new URL('../src/pages/Landing/', import.meta.url))
const sources = ['LandingPage.tsx', ...readdirSync(folder + 'components').map((file) => 'components/' + file)]
let loader, render
before(async () => {
  loader = await startLoader()
  // The router reads the address of the window when it is created.
  const location = { pathname: '/', search: '', hash: '', origin: 'http://localhost', href: 'http://localhost/' }
  const history = { state: null, replaceState() {}, pushState() {} }
  const window = { location, history, addEventListener() {}, removeEventListener() {}, document: { createElement() {} } }
  window.document.defaultView = window
  const { AuthContext } = await loader.load('/src/features/auth/context/authContextStore.ts')
  const { LanguageContext } = await loader.load('/src/locales/languageStore.ts')
  Object.defineProperty(globalThis, 'localStorage', { value: memoryStorage(), configurable: true })
  globalThis.window = window
  globalThis.document = window.document

  /** The HTML of an address, through the application's real router. */
  render = async (path, { language = 'en', signedIn = false, restoreFailed = false } = {}) => {
    location.pathname = path
    location.href = 'http://localhost' + path
    const { default: AppRouter } = await loader.load(`/src/app/router/AppRouter.tsx?at=${encodeURIComponent(path)}-${language}-${signedIn}-${restoreFailed}`)
    const auth = { user: null, isAuthenticated: signedIn, isLoading: false, restoreFailed, sessionExpired: false, signedOut: false, login() {}, logout() {}, retryRestore() {}, updateUser() {} }
    const words = { language, setLanguage() {}, text: (ar, en) => (language === 'ar' ? ar : en), t: (key) => key }
    const { prelude } = await prerender(createElement(AuthContext.Provider, { value: auth },
      createElement(LanguageContext.Provider, { value: words }, createElement(AppRouter))))
    return new Response(prelude).text()
  }
})
after(() => { delete globalThis.window; delete globalThis.document; return loader.close() })

const count = (html, text) => html.split(text).length - 1

test('/ shows the landing page to everyone, signed in or not', async () => {
  for (const signedIn of [false, true]) {
    const html = await render('/', { signedIn })
    assert.match(html, /class="imedora-landing"/)
    assert.match(html, /Every medical device/)
    assert.equal(count(html, 'im-capability-card '), 6)
    assert.doesNotMatch(html, /app-sidebar/)
  }
})

test('protected addresses show nothing of the application, and not the landing page, without a sign-in', async () => {
  for (const path of ['/dashboard', '/devices', '/inventory', '/users', '/no-such-page']) {
    const html = await render(path)
    assert.doesNotMatch(html, /app-sidebar|dashboard-shell|imedora-landing/, path)
  }
  assert.match(await render('/login'), /login-page/)
  assert.match(readFileSync(folder + '../../features/auth/components/ProtectedRoute.tsx', 'utf8'), /if \(!isAuthenticated\) \{[^}]*return <Navigate to="\/login" replace/)
})

test('a server that does not answer is not shown as being signed out', async () => {
  const html = await render('/devices', { restoreFailed: true })
  assert.match(html, /role="alert"/)
  assert.match(html, /could not be reached/)
  assert.doesNotMatch(html, /app-sidebar|login-page/)
})

test('both Login links open /login, there is no Sign Up, and every section link has its section', async () => {
  for (const language of ['ar', 'en']) {
    const html = await render('/', { language })
    assert.equal(count(html, 'href="/login"'), 2)
    assert.doesNotMatch(html, /sign ?up|إنشاء حساب|register/i)
    const { contactConfig } = await loader.load('/src/pages/Landing/contact.config.ts')
    const outside = [contactConfig.mapUrl, `mailto:${contactConfig.email}`] // the only links that leave the page
    for (const [, address] of html.matchAll(/<a[^>]* href="([^"]*)"/g)) {
      const href = address.replaceAll('&amp;', '&')
      if (href !== '/login' && !outside.includes(href)) assert.ok(href.startsWith('#') && html.includes(`id="${href.slice(1)}"`), href)
    }
  }
})

test('the landing page follows the language of the application', async () => {
  assert.match(await render('/', { language: 'ar' }), /<div class="page-shell lang-ar" id="home" dir="rtl">.*كل جهاز طبي/s)
  assert.match(await render('/', { language: 'en' }), /<div class="page-shell lang-en" id="home" dir="ltr">/)
  for (const file of sources) assert.doesNotMatch(readFileSync(folder + file, 'utf8'), /localStorage|documentElement/, file)
})

test('every landing style is limited to the landing page', () => {
  const css = postcss.parse(readFileSync(folder + 'LandingPage.css', 'utf8'))
  css.walkAtRules((rule) => assert.ok(['media', 'keyframes', 'supports'].includes(rule.name), '@' + rule.name))
  let rules = 0
  css.walkRules((rule) => {
    if (rule.parent.name === 'keyframes') return
    for (const selector of rule.selectors) {
      rules++
      assert.match(selector, /^(html:has\(\.imedora-landing\)( body| #root)?$|\.imedora-landing($|[\s:]))/, selector)
    }
  })
  assert.ok(rules > 200)
  const others = ['index.css', 'theme-dark.css', 'motion.css', 'components/Sidebar.css'].map((file) => readFileSync(folder + '../../' + file, 'utf8')).join('\n')
  css.walkAtRules('keyframes', (rule) => assert.ok(!new RegExp(`@keyframes ${rule.params}\\b`).test(others), rule.params))
})

test('the landing page has only the images it uses', () => {
  const code = sources.map((file) => readFileSync(folder + file, 'utf8')).join('\n')
  const used = [...code.matchAll(/assets\/([\w.-]+)"/g)].map((match) => match[1])
  for (const file of used) assert.ok(existsSync(folder + 'assets/' + file), file)
  assert.deepEqual([...new Set(used)].sort(), readdirSync(folder + 'assets').sort())
})
