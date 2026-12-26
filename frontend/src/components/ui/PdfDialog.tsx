import { useEffect, useRef, useState } from 'react'
import { Download, Printer } from 'lucide-react'

import { useLanguage } from '../../locales/languageStore'
import { apiErrorText } from '../../locales/apiErrors'
import { saveBlob } from '../../utils/openFile'
import { Dialog, Notice } from './form'
import { primaryButton, secondaryButton } from './form-styles'
import LoadingState from './loading-state'

/** Shows a PDF that needs the sign-in token. `load` runs once; what is shown, printed and saved is the same file.
 *  A `File` keeps its own name; `fileName` names a plain blob. */
export default function PdfDialog({ title, fileName, load, onClose }: { title: string; fileName: string; load: () => Promise<Blob>; onClose: () => void }) {
  const { language, text } = useLanguage()
  const [file, setFile] = useState<{ blob: Blob; url: string } | null>(null)
  const [error, setError] = useState<unknown>(null)
  const [attempt, setAttempt] = useState(0)
  const loader = useRef(load)
  const frame = useRef<HTMLIFrameElement>(null)
  useEffect(() => {
    let active = true
    let url = ''
    loader.current().then((blob) => { if (active) { url = URL.createObjectURL(blob); setFile({ blob, url }) } }).catch((reason: unknown) => { if (active) setError(reason) })
    return () => { active = false; if (url) URL.revokeObjectURL(url) }
  }, [attempt])

  return (
    <Dialog size="full" onClose={onClose} title={title} description={text('الملف المعروض هو نفسه الذي يُحمّل ويُطبع.', 'The file shown is the one you download and print.')}>
      {error ? <Notice tone="error" action={<button type="button" className={secondaryButton} onClick={() => { setError(null); setAttempt(attempt + 1) }}>{text('إعادة المحاولة', 'Retry')}</button>}>{apiErrorText(error, language)}</Notice>
        : !file ? <LoadingState label={text('جارٍ تجهيز الملف...', 'Preparing the file...')} count={4} />
        : <>
          <div className="mb-3 flex flex-wrap gap-2">
            <button type="button" className={primaryButton} onClick={() => saveBlob(file.blob, file.blob instanceof File ? file.blob.name : fileName)}><Download size={16} aria-hidden="true" />{text('تحميل PDF', 'Download PDF')}</button>
            <button type="button" className={secondaryButton} onClick={() => { frame.current?.contentWindow?.focus(); frame.current?.contentWindow?.print() }}><Printer size={16} aria-hidden="true" />{text('طباعة', 'Print')}</button>
          </div>
          <iframe ref={frame} src={file.url} title={title} className="h-[68dvh] w-full rounded-lg border border-slate-200 bg-slate-100" />
        </>}
    </Dialog>
  )
}
