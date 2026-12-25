import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { after, before, test } from 'node:test'
import { createElement } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { startLoader } from './load.mjs'

let loader, notices, Bubble, LanguageContext
before(async () => {
  loader = await startLoader()
  notices = await loader.load('/src/features/ai-assistant/answerNotice.ts')
  Bubble = (await loader.load('/src/features/ai-assistant/components/ChatMessageBubble.tsx')).default
  LanguageContext = (await loader.load('/src/locales/languageStore.ts')).LanguageContext
})
after(() => loader.close())

const PASS = { source: 'structured_data', data_available: true, outcome: 'PASS', checked: true, follow_ups: [], answer_type: 'hospital_records' }

function show(info, language, content = 'ANSWER') {
  const value = { language, setLanguage() {}, t: (key) => key, text: (ar, en) => (language === 'ar' ? ar : en) }
  const message = { id: '1', role: 'assistant', content, created_at: '2026-12-25T10:00:00Z', info }
  const html = renderToStaticMarkup(createElement(LanguageContext.Provider, { value }, createElement(Bubble, { message })))
  return html.replace(/<[^>]*>/g, ' ').replaceAll('&#x27;', "'").replaceAll('&quot;', '"')
}
/** Every notice text (both languages) found in what is shown. */
const found = (shown) => Object.values(notices.NOTICE_TEXT).flat().filter((words) => shown.includes(words))

test('only a checked PASS from hospital records is called verified', () => {
  for (const outcome of ['PASS', 'REVIEW_REQUIRED', 'BLOCK', undefined])
    for (const checked of [true, false, undefined])
      for (const answer_type of ['hospital_records', 'documents', 'general_knowledge'])
        for (const source of ['structured_data', 'mixed'])
          for (const reason_code of [null, 'NO_CHECKABLE_CLAIMS']) {
            const info = { outcome, checked, answer_type, source, reason_code }
            const verified = outcome === 'PASS' && checked === true && answer_type === 'hospital_records' && source !== 'mixed' && !reason_code
            assert.equal(notices.noticeOf(info) === 'verified', verified, JSON.stringify(info))
          }
})

test('exactly one notice, in the language of the interface only', () => {
  const cases = [PASS, { ...PASS, outcome: 'REVIEW_REQUIRED' }, { ...PASS, answer_type: 'documents' },
    { ...PASS, answer_type: 'documents', outcome: 'REVIEW_REQUIRED' }, { ...PASS, answer_type: 'general_knowledge' }, { ...PASS, outcome: 'BLOCK' }]
  for (const info of cases) for (const [index, language] of ['ar', 'en'].entries())
    assert.deepEqual(found(show(info, language)), [notices.NOTICE_TEXT[notices.noticeOf(info)][index]], `${language} ${JSON.stringify(info)}`)
})

test('an answer without a status is marked as not verified', () => {
  assert.deepEqual(found(show(undefined, 'ar')), [notices.NOTICE_TEXT.review[0]])
})

test('a withheld answer shows the fixed message and nothing of the text', () => {
  assert.ok(!show({ ...PASS, outcome: 'BLOCK' }, 'ar', 'WITHHELD-TEXT').includes('WITHHELD-TEXT'))
})

test('sources are shown, and the technical reason sits behind the details button', () => {
  const shown = show({ ...PASS, outcome: 'REVIEW_REQUIRED', reason_code: 'CLAIM_UNSUPPORTED', details: ['finding'],
    references: [{ kind: 'records', name: 'ticket', pages: [] }, { kind: 'document', name: 'Patient Monitoring', pages: [100] }, { kind: 'see_also', name: 'Manual X', pages: [] }] }, 'ar')
  for (const words of ['المصادر:', 'طلبات الصيانة', 'Patient Monitoring', 'للمزيد راجع:', 'Manual X', 'التفاصيل', 'CLAIM_UNSUPPORTED', 'finding'])
    assert.ok(shown.includes(words), words)
})

test('the notice texts are the same as the backend and mobile ones', () => {
  const read = (path) => readFileSync(fileURLToPath(new URL(`../../${path}`, import.meta.url)), 'utf8')
  const backend = read('backend/app/services/ai_notice.py')
  const mobile = [JSON.parse(read('mobile/lib/l10n/app_ar.arb')), JSON.parse(read('mobile/lib/l10n/app_en.arb'))]
  const keys = { verified: 'aiNoticeVerified', review: 'aiNoticeReview', documents: 'aiNoticeDocuments', documents_review: 'aiNoticeDocumentsReview', general: 'aiNoticeGeneral' }
  for (const [name, key] of Object.entries(keys)) notices.NOTICE_TEXT[name].forEach((words, i) => {
    assert.ok(backend.includes(words), `backend: ${words}`)
    assert.equal(mobile[i][key], words)
  })
})

test('a date keeps its order inside Arabic text', () => {
  assert.ok(show(PASS, 'ar', 'الموعد 2026-12-20 للجهاز NKH-002').includes('\u20662026-12-20\u2069 للجهاز NKH-002'))
})
