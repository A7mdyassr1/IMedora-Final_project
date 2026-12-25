import assert from 'node:assert/strict'
import { readdirSync, readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { after, before, test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { startLoader } from './load.mjs'

const src = fileURLToPath(new URL('../src/', import.meta.url))
const read = (path) => readFileSync(src + path, 'utf8')
const css = read('motion.css').replace(/\/\*[\s\S]*?\*\//g, '')
let loader
before(async () => { loader = await startLoader() })
after(() => loader.close())

test('entrances are short; only loading indicators repeat', () => {
  for (const [, seconds] of css.matchAll(/--motion-\w+: ([\d.]+)s/g)) assert.ok(Number(seconds) <= 0.4)
  for (const [, seconds] of css.matchAll(/animation-delay: ([\d.]+)s/g)) assert.ok(Number(seconds) <= 0.15)
  for (const [rule, selector] of css.matchAll(/([^{}]+)\{[^{}]*infinite[^{}]*\}/g)) assert.match(selector, /skeleton|app-loader/, rule)
})

test('no transform stays on a page: it would displace the fixed dialogs inside it', () => {
  assert.doesNotMatch(css, /\b(forwards|both)\b|will-change|(?:^|\s)transform:/)
  for (const [value] of css.matchAll(/animation: motion-(?:fade|rise|drop|dialog)[^;]*;/g)) assert.match(value, /backwards;/)
})

test('"reduce motion" stops every animation and transition', () => {
  const block = css.slice(css.indexOf('@media (prefers-reduced-motion: reduce)'))
  assert.match(block, /animation: none !important/)
  assert.match(block, /transition: none !important/)
})

test('a loading placeholder is announced once and is decorative otherwise', async () => {
  const { default: LoadingState } = await loader.load('/src/components/ui/loading-state.tsx')
  for (const variant of ['rows', 'cards', 'page']) {
    const html = renderToStaticMarkup(createElement(LoadingState, { label: 'Loading devices...', variant }))
    assert.match(html, /^<div role="status" aria-live="polite"/)
    assert.equal(html.split('Loading devices...').length, 2)
    assert.ok(html.indexOf('aria-hidden="true"') < html.indexOf('skeleton'))
  }
})

test('icons come from one family, in the standard sizes', () => {
  const sizes = new Set()
  for (const file of readdirSync(src, { recursive: true }).filter((name) => name.endsWith('.tsx'))) {
    const code = read(file)
    assert.doesNotMatch(code, /from '(?!lucide-react'|\.)[^']*(?:icon|heroicons|fontawesome)[^']*'/i, file)
    for (const [, size] of code.matchAll(/\bsize=\{(\d+)\}/g)) sizes.add(Number(size))
  }
  assert.deepEqual([...sizes].filter((size) => ![14, 16, 18, 20, 24, 32, 48, 64].includes(size)), [])
})
