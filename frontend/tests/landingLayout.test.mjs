// The layout of the landing page at the widths where it was broken on 2026-12-26, measured in a real browser.
import assert from 'node:assert/strict'
import { after, before, test } from 'node:test'
import { browserPath, openApp } from './browser.mjs'

const options = { skip: browserPath ? false : 'no Edge, Chrome or Chromium found: set BROWSER_PATH' }
let app
before(async () => { if (browserPath) app = await openApp() })
after(() => app?.close())

const start = async (language) => {
  await app.open('/')
  await app.run((value) => localStorage.setItem('imedora-language', value), language)
  await app.reload()
  await app.until((value) => document.documentElement.lang === value && document.querySelector('.hero-image')?.complete, language)
  await app.run(() => {
    const still = document.createElement('style')
    still.textContent = '.imedora-landing * { animation: none !important; transition: none !important; }'
    document.head.append(still)
  })
}

test('small windows: the menu button is inside, and the open menu hides the page behind it', options, async () => {
  for (const language of ['ar', 'en']) {
    await start(language)
    for (const width of [320, 375, 768]) {
      await app.size(width)
      const at = `${width} ${language}`
      const button = await app.run(() => { const box = document.querySelector('.menu-toggle').getBoundingClientRect(); return [box.left, box.right] })
      assert.ok(button[0] >= 0 && button[1] <= width, `${at}: ${button}`)
      await app.click('.menu-toggle')
      await app.until(() => document.querySelector('.menu-toggle').getAttribute('aria-expanded') === 'true')
      const menu = await app.run(() => {
        const nav = document.querySelector('.nav-links')
        const [panel, hero] = [nav, document.querySelector('.hero-section')].map((element) => element.getBoundingClientRect())
        return { colour: getComputedStyle(nav).backgroundColor, covers: panel.left <= hero.left && panel.right >= hero.right }
      })
      assert.match(menu.colour, /^rgb\(/, `${at}: the menu is transparent`) // rgba(...) = see-through
      assert.ok(menu.covers, `${at}: the page shows beside the menu`)
      await app.click('.menu-toggle')
    }
  }
})

test('the cards on the picture stay inside the window and never cover each other', options, async () => {
  for (const language of ['ar', 'en']) {
    await start(language)
    for (const width of [320, 375, 390, 412, 768, 821, 900, 1024, 1150, 1180, 1181, 1440]) {
      await app.size(width)
      const problems = await app.run(() => {
        const cards = [...document.querySelectorAll('.floating-card')].filter((card) => card.getClientRects().length).map((card) => card.getBoundingClientRect())
        const apart = 7 // each card floats up to 7px, on its own rhythm
        return cards.flatMap((a, i) => [
          ...(a.left < 0 || a.right > document.documentElement.clientWidth ? [`card ${i} leaves the window`] : []),
          ...cards.slice(i + 1).filter((b) => a.left < b.right && b.left < a.right && a.top < b.bottom + apart && b.top < a.bottom + apart).map(() => `card ${i} is covered`),
        ])
      })
      assert.deepEqual(problems, [], `${width} ${language}`)
    }
  }
})

test('the highlighted link follows the page', options, async () => {
  await app.size(1440)
  await start('en')
  const active = (href) => app.until((value) => document.querySelector('.nav-link-active')?.getAttribute('href') === value, href)
  await active('#home')
  await app.click('.nav-links a[href="#contact"]')
  await active('#contact')
  await app.run(() => window.scrollTo({ top: 0, behavior: 'instant' }))
  await active('#home')
})
