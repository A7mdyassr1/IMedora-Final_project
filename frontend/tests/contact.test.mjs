// The Contact Us section of the landing page: placeholder details only, and a form that never claims to have sent a message.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { after, before, test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { startLoader } from './load.mjs'

const file = (path) => readFileSync(new URL('../src/pages/Landing/' + path, import.meta.url), 'utf8')
let loader, form, contact, html
before(async () => {
  loader = await startLoader()
  form = await loader.load('/src/pages/Landing/contactForm.ts')
  contact = (await loader.load('/src/pages/Landing/contact.config.ts')).contactConfig
  const { default: ContactSection } = await loader.load('/src/pages/Landing/components/ContactSection.tsx')
  html = (language) => renderToStaticMarkup(createElement(ContactSection, { language })).replaceAll('&amp;', '&')
})
after(() => loader.close())

const complete = { name: 'Test Person', email: 'person@example.com', subject: 'Question', message: 'Hello' }

test('every field is required, and spaces are not an answer', () => {
  const all = { name: 'required', email: 'required', subject: 'required', message: 'required' }
  assert.deepEqual(form.validateContact(form.emptyMessage), all)
  assert.deepEqual(form.validateContact({ name: ' ', email: '  ', subject: '\t', message: '\n' }), all)
  assert.deepEqual(form.validateContact(complete), {})
})

test('the email address has to be one', () => {
  for (const email of ['person', 'person@', '@example.com', 'person@example', 'a b@example.com', 'a@b@example.com', 'a@example..com', 'a@.com']) {
    assert.deepEqual(form.validateContact({ ...complete, email }), { email: 'email' }, email)
  }
  for (const email of ['a.b+c@mail.example.com', ' person@example.com ', 'شخص@example.com']) {
    assert.deepEqual(form.validateContact({ ...complete, email }), {}, email)
  }
})

test('the demo reports that nothing was delivered, and makes no request', async () => {
  const original = globalThis.fetch
  let requests = 0
  globalThis.fetch = () => { requests++; throw new Error('no request expected') }
  try {
    assert.deepEqual(await form.submitContact(complete), { delivered: false })
    await assert.rejects(form.submitContact({ ...complete, email: 'person' }))
  } finally { globalThis.fetch = original }
  assert.equal(requests, 0)
  assert.doesNotMatch(file('contactForm.ts') + file('components/ContactSection.tsx'), /fetch\(|axios|XMLHttpRequest|sendBeacon|[lL]ocalStorage|sessionStorage/)
})

test('the contact details are placeholders and marked as such', () => {
  assert.equal(contact.isDemo, true)
  assert.match(contact.email, /\.example$/)
  assert.doesNotMatch(contact.phone.label, /\d{4}/)
  assert.deepEqual([contact.phone.number, contact.whatsappUrl, ...contact.social.map((item) => item.url)], [null, null, null, null])
  for (const [language, badge, notice, nothingSent] of [
    ['en', 'Demo', 'all contact details here are examples', 'your message will not be sent or saved'],
    ['ar', 'بيانات تجريبية', 'كل بيانات التواصل هنا أمثلة', 'لن يتم إرسال رسالتك أو حفظها'],
  ]) {
    const page = html(language)
    assert.equal(page.split(`class="im-contact-badge">${badge}<`).length - 1, 4, language)
    for (const text of [notice, nothingSent, contact.address[language], contact.email, contact.phone.label]) assert.ok(page.includes(text), text)
  }
})

test('only the map and the email are links; what has no address is disabled', () => {
  for (const language of ['ar', 'en']) {
    const page = html(language)
    assert.deepEqual([...page.matchAll(/<a[^>]* href="([^"]*)"/g)].map((match) => match[1]), [`mailto:${contact.email}`, contact.mapUrl])
    assert.match(page, /<a[^>]*google\.com\/maps[^>]*target="_blank" rel="noopener noreferrer"/)
    assert.equal(page.match(/<button[^>]* disabled=""/g).length, 1 + contact.social.length)
    assert.doesNotMatch(page, /<iframe|tel:|wa\.me/)
  }
})

test('every field has its label, in the direction of the language', () => {
  for (const [language, direction] of [['ar', 'rtl'], ['en', 'ltr']]) {
    const page = html(language)
    assert.ok(page.startsWith(`<section class="im-contact" id="contact" dir="${direction}"`))
    for (const field of form.contactFields) {
      assert.match(page, new RegExp(`<label for="im-contact-${field}">[^<]+</label><(input|textarea)[^>]* id="im-contact-${field}"`))
    }
    assert.ok(page.includes('<div role="status"></div><div role="alert"></div>'))
  }
})
