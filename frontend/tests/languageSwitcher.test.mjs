// The language selector of the landing page, the sign-in page and the dashboard, used in a real browser.
import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { after, before, test } from 'node:test'
import { browserPath, openApp } from './browser.mjs'

const read = (path) => readFileSync(new URL('../src/' + path, import.meta.url), 'utf8')
const options = { skip: browserPath ? false : 'no Edge, Chrome or Chromium found: set BROWSER_PATH' }
const [option, menu] = ['.language-option', '.language-menu']
let app
before(async () => { if (browserPath) app = await openApp() })
after(() => app?.close())

const html = () => app.run(() => ({ lang: document.documentElement.lang, dir: document.documentElement.dir, saved: localStorage.getItem('imedora-language') }))
const isOpen = () => app.run((s) => document.querySelector(s) !== null, menu)
const openMenu = async () => {
  await app.click('.language-switcher')
  await app.until((s) => document.querySelector(s)?.getAnimations().length === 0, menu)
}
const closed = () => app.until((s) => document.querySelector(s) === null, menu)
const start = async (path, language) => {
  await app.open(path)
  await app.run((value) => localStorage.setItem('imedora-language', value), language)
  await app.reload()
}

test('one selector everywhere, and no native list on the landing page', () => {
  for (const page of ['pages/Landing/LandingPage.tsx', 'pages/Login/LoginPage.tsx', 'components/layout/Header.tsx']) {
    assert.match(read(page), /<LanguageSwitcher \/>/, page)
  }
  assert.doesNotMatch(read('pages/Landing/LandingPage.tsx'), /<select/)
})

test('the texts of the landing page are in the translation file', () => {
  const files = ['LandingPage.tsx', ...readdirSync(new URL('../src/pages/Landing/components', import.meta.url)).map((file) => 'components/' + file)]
  for (const file of files) assert.doesNotMatch(read('pages/Landing/' + file), /[\u0600-\u06ff]/, file)
})

test('the menu opens with both languages, the current one selected, inside the window', options, async () => {
  for (const [width, language] of [[1440, 'ar'], [1440, 'en'], [390, 'ar'], [390, 'en']]) {
    await app.size(width)
    await start('/', language)
    assert.equal(await isOpen(), false)
    await openMenu()
    const seen = await app.run(() => {
      const box = document.querySelector('.language-menu').getBoundingClientRect()
      const button = document.querySelector('.language-switcher')
      return {
        items: [...document.querySelectorAll('.language-option')].map((item) => {
          const { x, y, width, height } = item.getBoundingClientRect()
          return [item.innerText.replace(/\s+/g, ' ').trim(), item.getAttribute('aria-checked'), height >= 44, item.contains(document.elementFromPoint(x + width / 2, y + height / 2))]
        }),
        expanded: button.getAttribute('aria-expanded'), label: button.getAttribute('aria-label'), role: document.querySelector('.language-menu').getAttribute('role'),
        gap: Math.round(box.top - button.getBoundingClientRect().bottom), inside: box.left >= 0 && box.right <= document.documentElement.clientWidth,
      }
    })
    assert.deepEqual(seen, {
      items: [['ع العربية', String(language === 'ar'), true, true], ['EN English', String(language === 'en'), true, true]],
      expanded: 'true', role: 'menu', gap: 8, inside: true,
      label: language === 'ar' ? 'اختيار اللغة، الحالية العربية' : 'Choose language, currently English',
    }, `${language} ${width}`)
  }
})

test('choosing English turns the page at once; it stays after a refresh and on the sign-in page', options, async () => {
  await app.size(1440)
  await start('/', 'ar')
  assert.deepEqual(await html(), { lang: 'ar', dir: 'rtl', saved: 'ar' })
  await app.run(() => { window.samePage = true; window.scrollTo({ top: 300, behavior: 'instant' }) })
  await openMenu()
  await app.click(option + '[lang="en"]')
  await closed()
  const english = { lang: 'en', dir: 'ltr', saved: 'en' }
  assert.deepEqual(await html(), english)
  assert.deepEqual(await app.run(() => [window.samePage, Math.round(window.scrollY), document.querySelector('.page-shell').dir, /Every medical device/.test(document.querySelector('h1').innerText)]), [true, 300, 'ltr', true])
  await app.reload()
  assert.deepEqual(await html(), english)
  await app.open('/login')
  assert.deepEqual(await html(), english)
  await openMenu()
  await app.click(option + '[lang="ar"]')
  await closed()
  await app.open('/')
  assert.deepEqual(await html(), { lang: 'ar', dir: 'rtl', saved: 'ar' })
})

test('Escape and a click outside close the menu without a change', options, async () => {
  await app.size(1440)
  await start('/', 'ar')
  await openMenu()
  await app.press('Escape', 27)
  await closed()
  await app.until(() => document.activeElement.className === 'language-switcher') // the focus returns to the button
  await openMenu()
  await app.click('.hero-intro')
  await closed()
  assert.equal((await html()).lang, 'ar')
})

test('the keyboard alone changes the language', options, async () => {
  await start('/', 'ar')
  await app.run(() => document.querySelector('.language-switcher').focus())
  await app.press('Enter', 13)
  await app.until(() => document.activeElement.lang === 'ar' && document.activeElement.matches('.language-option'))
  await app.press('ArrowDown', 40)
  await app.until(() => document.activeElement.matches('.language-option[lang="en"]'))
  assert.notEqual(await app.run(() => getComputedStyle(document.activeElement).outlineStyle), 'none')
  await app.press('Enter', 13)
  await closed()
  assert.equal((await html()).dir, 'ltr')
  await app.until(() => document.activeElement.className === 'language-switcher') // the focus returns to the button
})
