import { useState } from 'react'
import { ImagePlus, RefreshCw, Star, Trash2 } from 'lucide-react'

import { Dialog, DialogActions, Notice } from '../../../components/ui/form'
import { secondaryButton } from '../../../components/ui/form-styles'
import ImagePicker, { type ImageChange } from '../../../components/ui/ImagePicker'
import { apiErrorText } from '../../../locales/apiErrors'
import { displayPart } from '../../../locales/displayLabels'
import { useLanguage } from '../../../locales/languageStore'
import { stockService } from '../../../services/inventory.service'
import type { PartDetails } from '../../../types/inventory.types'
import { PartPhoto } from './bits'

const MAX_PHOTOS = 8

/** The part's photos: look, and for managers add, replace, choose the main one, delete. */
export default function PhotosPanel({ part, canManage }: { part: PartDetails; canManage: boolean }) {
  const { language, text } = useLanguage()
  const [chosen, setChosen] = useState<string | null>(null)
  const [dialog, setDialog] = useState<'add' | 'replace' | 'delete' | null>(null)
  const [file, setFile] = useState<ImageChange>(undefined)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const photo = part.photos.find((p) => p.id === chosen) ?? part.photos[0]
  const act = async (work: () => Promise<unknown>) => {
    setBusy(true); setError('')
    try { await work(); setDialog(null); setFile(undefined) } catch (reason) { setError(apiErrorText(reason, language)) } finally { setBusy(false) }
  }
  const open = (next: typeof dialog) => { setError(''); setFile(undefined); setDialog(next) }
  const tool = `${secondaryButton} px-3`
  return (
    <div className="space-y-3">
      <PartPhoto part={part} photo={photo?.id ?? null} size="aspect-square w-full max-w-sm mx-auto" icon={32} />
      {part.photos.length > 1 && <div className="flex flex-wrap justify-center gap-2">{part.photos.map((p, index) => <button key={p.id} type="button" aria-pressed={p.id === photo?.id} aria-label={text(`الصورة ${index + 1}`, `Photo ${index + 1}`)} onClick={() => setChosen(p.id)} className={`rounded-lg ${p.id === photo?.id ? 'ring-2 ring-teal-700' : ''}`}><PartPhoto part={part} photo={p.id} size="h-14 w-14" /></button>)}</div>}
      {error && !dialog && <Notice tone="error">{error}</Notice>}
      {canManage && <div className="flex flex-wrap justify-center gap-2">
        {part.photos.length < MAX_PHOTOS && <button type="button" className={tool} disabled={busy} onClick={() => open('add')}><ImagePlus size={16} aria-hidden="true" />{text('إضافة صورة', 'Add photo')}</button>}
        {photo && <>
          <button type="button" className={tool} disabled={busy} onClick={() => open('replace')}><RefreshCw size={16} aria-hidden="true" />{text('استبدال', 'Replace')}</button>
          {!photo.is_main && <button type="button" className={tool} disabled={busy} onClick={() => void act(() => stockService.mainPhoto(part.id, photo.id))}><Star size={16} aria-hidden="true" />{text('جعلها الرئيسية', 'Make main')}</button>}
          <button type="button" className={tool} disabled={busy} onClick={() => open('delete')}><Trash2 size={16} aria-hidden="true" />{text('حذف', 'Delete')}</button>
        </>}
      </div>}
      {(dialog === 'add' || dialog === 'replace') && <Dialog busy={busy} onClose={() => open(null)} title={dialog === 'add' ? text('إضافة صورة', 'Add photo') : text('استبدال الصورة', 'Replace photo')} description={displayPart(part, language)}>
        <form onSubmit={(event) => { event.preventDefault(); if (file) void act(async () => { const saved = await (dialog === 'add' ? stockService.addPhoto(part.id, file) : stockService.replacePhoto(part.id, photo.id, file)); setChosen(saved.photos.find((p) => !part.photos.some((old) => old.id === p.id))?.id ?? null) }) }}>
          {error && <Notice tone="error">{error}</Notice>}
          <ImagePicker label={text('صورة القطعة', 'Part photo')} current={<PartPhoto part={part} photo={dialog === 'replace' ? photo.id : null} size="h-full w-full" />} hasCurrent={false} change={file} onChange={setFile} disabled={busy} />
          <DialogActions submitLabel={text('حفظ الصورة', 'Save photo')} busy={busy} disabled={!file} onCancel={() => open(null)} />
        </form>
      </Dialog>}
      {dialog === 'delete' && photo && <Dialog busy={busy} onClose={() => open(null)} title={text('حذف الصورة؟', 'Delete the photo?')} description={photo.is_main && part.photos.length > 1 ? text('ستصبح الصورة التالية هي الرئيسية.', 'The next photo becomes the main one.') : undefined}>
        {error && <Notice tone="error">{error}</Notice>}
        <div className="flex justify-center"><PartPhoto part={part} photo={photo.id} size="h-40 w-40" icon={32} /></div>
        <DialogActions danger submitLabel={text('حذف الصورة', 'Delete photo')} busy={busy} onCancel={() => open(null)} onSubmit={() => void act(() => stockService.deletePhoto(part.id, photo.id))} />
      </Dialog>}
    </div>
  )
}
