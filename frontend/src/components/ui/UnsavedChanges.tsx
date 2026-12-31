import { useEffect } from 'react'
import { useBlocker } from 'react-router-dom'

import { useLanguage } from '../../locales/languageStore'
import { Dialog } from './form'
import { dangerButton, primaryButton } from './form-styles'

export function LeaveDialog({ onStay, onLeave }: { onStay: () => void; onLeave: () => void }) {
  const { text } = useLanguage()
  return (
    <Dialog title={text('لديك تغييرات غير محفوظة', 'You have unsaved changes')} onClose={onStay}
      description={text('إذا خرجت الآن فستفقد ما كتبته ولم تحفظه.', 'If you leave now, what you entered and did not save is lost.')}>
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" className={primaryButton} onClick={onStay}>{text('البقاء والمتابعة', 'Stay here')}</button>
        <button type="button" className={dangerButton} onClick={onLeave}>{text('الخروج دون حفظ', 'Leave without saving')}</button>
      </div>
    </Dialog>
  )
}

/** Asks before leaving the page (links, back button, reload) while there are unsaved changes. */
export default function UnsavedChanges({ when }: { when: boolean }) {
  const blocker = useBlocker(({ currentLocation, nextLocation }) => when && currentLocation.pathname !== nextLocation.pathname)
  useEffect(() => {
    if (!when) return
    const warn = (event: BeforeUnloadEvent) => event.preventDefault()
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [when])
  return blocker.state === 'blocked' ? <LeaveDialog onStay={blocker.reset} onLeave={blocker.proceed} /> : null
}
