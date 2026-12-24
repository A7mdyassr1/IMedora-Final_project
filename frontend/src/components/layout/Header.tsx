import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import {
  Search,
  Bell,
  Plus,
  X,
  AlertCircle,
  ImagePlus,
  Menu,
  CheckCheck,
  RotateCw,
  ChevronDown,
  LogOut,
  UserRound,
} from 'lucide-react'
import { deviceService } from '../../services/device.service'
import { ticketService } from '../../services/ticket.service'
import { notificationService } from '../../services/notification.service'
import { useAuth } from '../../features/auth/context/AuthContext'
import { useNotifications } from '../../features/notifications/hooks/useNotifications'
import NotificationItemCard from '../../features/notifications/components/NotificationItemCard'
import { TICKET_CATEGORIES, TICKET_PRIORITIES, type TicketCallerContext, type TicketCategory, type TicketPriority } from '../../types/ticket.types'
import type { DeviceResponse } from '../../types/device.types'
import LanguageSwitcher from '../LanguageSwitcher'
import imedoraLogo from '../../assets/imedora-logo-png.png'
import { useLanguage } from '../../locales/languageStore'
import { getLanguageDirection } from '../../locales/direction.utils'
import {
  displayDepartmentName,
  displayDeviceName,
  displayTicketCategory,
  displayTicketPriority,
} from '../../locales/displayLabels'

interface HeaderProps {
  mobileOpen: boolean
  onMenuClick: () => void
}

interface SelectedTicketImage {
  file: File
  previewUrl: string
}

function Header({ mobileOpen, onMenuClick }: HeaderProps) {
  const { language, t, text } = useLanguage()
  const direction = getLanguageDirection(language)
  const { user, logout } = useAuth()
  const navigate = useNavigate()
  const [search, setSearch] = useState('')
  const [notificationsOpen, setNotificationsOpen] = useState(false)
  const [userMenuOpen, setUserMenuOpen] = useState(false)
  const [reportOpen, setReportOpen] = useState(false)
  const [reportCycle, setReportCycle] = useState(0)
  const [deviceResult, setDeviceResult] = useState<{ key: string; devices: DeviceResponse[]; error: boolean } | null>(null)
  const [devicesRetryKey, setDevicesRetryKey] = useState(0)
  const [deviceId, setDeviceId] = useState('')
  const [category, setCategory] = useState<TicketCategory | ''>('')
  const [priority, setPriority] = useState<TicketPriority>('medium')
  const [description, setDescription] = useState('')
  const [selectedImages, setSelectedImages] = useState<SelectedTicketImage[]>([])
  const selectedImagesRef = useRef<SelectedTicketImage[]>([])
  const [formError, setFormError] = useState('')
  const [success, setSuccess] = useState(false)
  const [attachmentUploadWarning, setAttachmentUploadWarning] = useState(false)
  const [submitting, setSubmitting] = useState(false)

  const {
    items: headerNotifications,
    unreadCount,
    loading: notificationsLoading,
    error: notificationsError,
    actionBusy: notificationActionBusy,
    retry: retryNotifications,
    markAsRead: markNotificationAsRead,
    markAllAsRead: markAllNotificationsAsRead,
  } = useNotifications({ filter: 'all', pageSize: 6 })

  const notificationRef = useRef<HTMLDivElement>(null)
  const userMenuRef = useRef<HTMLDivElement>(null)
  const deviceLoadKey = `${user?.id ?? ''}:${devicesRetryKey}:${reportCycle}`
  const devices = deviceResult?.key === deviceLoadKey ? deviceResult.devices : []
  const devicesLoading = reportOpen && Boolean(user) && deviceResult?.key !== deviceLoadKey
  const devicesError = reportOpen && (!user || (deviceResult?.key === deviceLoadKey && deviceResult.error))
  const localizedRole: Record<string, 'appAdmin' | 'biomedicalEngineer' | 'technicianRole' | 'departmentUser'> = {
    admin: 'appAdmin', biomedical_engineer: 'biomedicalEngineer', technician: 'technicianRole', department_user: 'departmentUser',
  }

  const handleLogout = async () => {
    setUserMenuOpen(false)
    await logout()
    navigate('/login', { replace: true })
  }

  const openReportForm = useCallback(() => {
    setDevicesRetryKey(0)
    setDeviceId('')
    setCategory('')
    setPriority('medium')
    setDescription('')
    for (const image of selectedImagesRef.current) URL.revokeObjectURL(image.previewUrl)
    selectedImagesRef.current = []
    setSelectedImages([])
    setFormError('')
    setSuccess(false)
    setAttachmentUploadWarning(false)
    setReportCycle((cycle) => cycle + 1)
    setReportOpen(true)
  }, [])

  const closeReportForm = useCallback(() => {
    for (const image of selectedImagesRef.current) URL.revokeObjectURL(image.previewUrl)
    selectedImagesRef.current = []
    setSelectedImages([])
    setReportOpen(false)
  }, [])

  useEffect(() => {
    if (!reportOpen || !user) return
    let active = true
    deviceService.listDevices({ page_size: 100 })
      .then((result) => {
        if (!active) return
        const eligible = result.items.filter((device) =>
          device.organization_id === user.organization_id &&
          (user.role === 'admin' || device.hospital_id === user.hospital_id) &&
          !device.is_archived,
        )
        setDeviceResult({ key: deviceLoadKey, devices: eligible, error: false })
      })
      .catch(() => {
        if (active) setDeviceResult({ key: deviceLoadKey, devices: [], error: true })
      })

    return () => { active = false }
  }, [reportOpen, user, deviceLoadKey])

  useEffect(() => () => {
    for (const image of selectedImagesRef.current) URL.revokeObjectURL(image.previewUrl)
  }, [])

  function replaceSelectedImages(next: SelectedTicketImage[]) {
    const retainedUrls = new Set(next.map((image) => image.previewUrl))
    for (const image of selectedImagesRef.current) {
      if (!retainedUrls.has(image.previewUrl)) URL.revokeObjectURL(image.previewUrl)
    }
    selectedImagesRef.current = next
    setSelectedImages(next)
  }

  function selectTicketImages(event: React.ChangeEvent<HTMLInputElement>) {
    const files = Array.from(event.currentTarget.files ?? [])
    event.currentTarget.value = ''
    if (selectedImages.length + files.length > 3) {
      setFormError(text('يمكن إرفاق ٣ صور كحد أقصى للبلاغ.', 'You can attach up to 3 images per ticket.'))
      return
    }
    const invalidType = files.find((file) => !['image/jpeg', 'image/png'].includes(file.type))
    if (invalidType) {
      setFormError(text('يسمح بإرفاق صور JPEG أو PNG فقط.', 'Only JPEG or PNG images are allowed.'))
      return
    }
    if (files.some((file) => file.size > 5 * 1024 * 1024)) {
      setFormError(text('يجب ألا يتجاوز حجم الصورة الواحدة ٥ ميغابايت.', 'Each image must not exceed 5 MB.'))
      return
    }
    replaceSelectedImages([...selectedImages, ...files.map((file) => ({ file, previewUrl: URL.createObjectURL(file) }))])
    setFormError('')
  }

  async function submitTicket(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (submitting) return
    const trimmedDescription = description.trim()
    if (!deviceId) {
      setFormError(text('يرجى اختيار الجهاز المرتبط بالمشكلة.', 'Please select the device associated with the issue.'))
      return
    }
    if (!category) {
      setFormError(text('يرجى اختيار نوع المشكلة.', 'Please select the issue category.'))
      return
    }
    if (!trimmedDescription) {
      setFormError(text('يرجى كتابة وصف للمشكلة.', 'Please enter a problem description.'))
      return
    }
    if (trimmedDescription.length > 2000) {
      setFormError(text('يجب ألا يتجاوز وصف المشكلة ٢٠٠٠ حرف.', 'The description must not exceed 2,000 characters.'))
      return
    }
    if (!user) {
      setFormError(text('تعذر التحقق من حسابك. يرجى تسجيل الدخول والمحاولة مجددًا.', 'Could not verify your account. Please sign in and try again.'))
      return
    }
    if (user.role === 'department_user' && !user.department_id) {
      setFormError(text('لا يمكن إرسال البلاغ لأن حسابك غير مرتبط بقسم.', 'Cannot submit ticket because your account is not assigned to a department.'))
      return
    }

    const caller: TicketCallerContext = {
      user_id: user.id,
      full_name: user.full_name,
      organization_id: user.organization_id,
      hospital_id: user.hospital_id,
      department_id: user.department_id,
      role: user.role,
    }

    setSubmitting(true)
    setFormError('')
    try {
      const ticket = await ticketService.createTicket({
        device_id: deviceId,
        category,
        description: trimmedDescription,
        priority,
      }, caller)
      let failedToUploadAttachments = false
      for (const image of selectedImages) {
        try {
          await ticketService.uploadAttachment(ticket.id, image.file, caller)
        } catch {
          failedToUploadAttachments = true
          break
        }
      }
      setAttachmentUploadWarning(failedToUploadAttachments)
      notificationService.notifyDomainUpdated?.()
      setSuccess(true)
      window.setTimeout(() => {
        closeReportForm()
        navigate(`/tickets/${encodeURIComponent(ticket.id)}`)
      }, 700)
    } catch (error) {
      const message = error instanceof Error ? error.message : ''
      if (message.includes('department')) setFormError(text('لا يمكن إرسال البلاغ لأن حسابك غير مرتبط بقسم.', 'Cannot submit ticket because your account is not assigned to a department.'))
      else if (message.includes('Device not found')) setFormError(text('الجهاز المحدد غير متاح ضمن نطاق حسابك.', 'The selected device is not available within your account scope.'))
      else if (message.includes('Archived devices')) setFormError(text('لا يمكن الإبلاغ عن جهاز مؤرشف.', 'Cannot report an issue on an archived device.'))
      else setFormError(text('تعذر إرسال البلاغ الآن. يرجى المحاولة مرة أخرى.', 'Could not submit the ticket right now. Please try again.'))
    } finally {
      setSubmitting(false)
    }
  }

  // إغلاق الإشعارات عند الضغط خارجها
  useEffect(() => {
    function handleOutsideClick(event: MouseEvent) {
      if (
        notificationRef.current &&
        !notificationRef.current.contains(event.target as Node)
      ) {
        setNotificationsOpen(false)
      }
      if (userMenuRef.current && !userMenuRef.current.contains(event.target as Node)) {
        setUserMenuOpen(false)
      }
    }

    function handleEscape(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        setNotificationsOpen(false)
        setUserMenuOpen(false)
        closeReportForm()
      }
    }

    document.addEventListener('mousedown', handleOutsideClick)
    document.addEventListener('keydown', handleEscape)

    return () => {
      document.removeEventListener('mousedown', handleOutsideClick)
      document.removeEventListener('keydown', handleEscape)
    }
  }, [closeReportForm])

  return (
    <>
      <header className="dashboard-header" dir={direction}>
        <button
          type="button"
          className="mobile-menu-button"
          onClick={onMenuClick}
          aria-label={mobileOpen ? t('closeMenu') : t('openMenu')}
          aria-expanded={mobileOpen}
        >
          <Menu size={21} />
        </button>

        <Link to="/dashboard" className="header-brand" aria-label={text('الانتقال إلى لوحة التحكم', 'Go to dashboard')}>
          <img src={imedoraLogo} alt="IMedora" />
          <span><strong>IMedora</strong><small>{t('sidebarBrand')}</small></span>
        </Link>

        <div className="header-search">
          <Search size={20} />

          <input
            type="search"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
            placeholder={t('headerSearch')}
            aria-label={t('searchSystem')}
          />

          {search && (
            <button
              type="button"
              className="search-clear"
              onClick={() => setSearch('')}
            aria-label={t('clearSearch')}
            >
              <X size={16} />
            </button>
          )}
        </div>

        <div className="header-actions">
          <button
            type="button"
            className="header-report-button"
            onClick={() => {
              setNotificationsOpen(false)
              openReportForm()
            }}
          >
            <Plus size={18} />
            <span>{t('reportProblem')}</span>
          </button>

          <div className="notification-wrapper" ref={notificationRef}>
            <button
              type="button"
              className="header-notifications"
              onClick={() => {
                setNotificationsOpen((previous) => {
                  const next = !previous
                  if (next) retryNotifications()
                  return next
                })
              }}
              aria-label={unreadCount > 0 ? `${t('notifications')} (${unreadCount})` : t('notifications')}
              aria-expanded={notificationsOpen}
            >
              <Bell size={21} />
              {unreadCount > 0 && (
                <span className="notification-badge">
                  {unreadCount > 99 ? '99+' : unreadCount}
                </span>
              )}
            </button>

            {notificationsOpen && (
              <div
                className="notification-panel"
                role="dialog"
                aria-label={t('notifications')}
                dir={direction}
              >
                <div className="panel-heading">
                  <div className="flex items-center gap-2">
                    <strong>{t('notifications')}</strong>
                    {unreadCount > 0 && (
                      <span className="rounded-full bg-teal-100 px-2 py-0.5 text-[11px] font-bold text-teal-900 tabular-nums">
                        {unreadCount} {t('newNotifications')}
                      </span>
                    )}
                  </div>

                  <div className="flex items-center gap-2">
                    {unreadCount > 0 && (
                      <button
                        type="button"
                        disabled={notificationActionBusy}
                        onClick={() => void markAllNotificationsAsRead().catch(() => undefined)}
                        className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-bold text-[#149978] hover:bg-teal-50 disabled:opacity-50"
                        title={t('markAllRead')}
                      >
                        <CheckCheck size={14} aria-hidden="true" />
                        <span>{t('markAllRead')}</span>
                      </button>
                    )}

                    <button
                      type="button"
                      onClick={() => setNotificationsOpen(false)}
                      aria-label={t('closeNotifications')}
                    >
                      <X size={17} />
                    </button>
                  </div>
                </div>

                {notificationsLoading ? (
                  <div role="status" className="notification-empty">
                    <span className="h-6 w-6 animate-spin rounded-full border-2 border-teal-100 border-t-teal-700" aria-hidden="true" />
                    <span>{t('loadingNotifications')}</span>
                  </div>
                ) : notificationsError ? (
                  <div role="alert" className="notification-empty">
                    <strong>{t('notificationLoadError')}</strong>
                    <span>{notificationsError}</span>
                    <button
                      type="button"
                      onClick={retryNotifications}
                      className="mt-1 inline-flex items-center gap-1 rounded-lg bg-[#149978] px-3 py-1.5 text-xs font-bold text-white"
                    >
                      <RotateCw size={13} aria-hidden="true" />
                      <span>{t('retryNotifications')}</span>
                    </button>
                  </div>
                ) : headerNotifications.length === 0 ? (
                  <div className="notification-empty">
                    <Bell size={25} />
                    <strong>{t('noNotifications')}</strong>
                    <span>
                      {t('notificationEmptyHint')}
                    </span>
                  </div>
                ) : (
                  <div className="notification-list">
                    {headerNotifications.map((item) => (
                      <NotificationItemCard
                        key={item.id}
                        notification={item}
                        compact
                        busy={notificationActionBusy}
                        onMarkAsRead={(id) => void markNotificationAsRead(id).catch(() => undefined)}
                        onNavigate={() => setNotificationsOpen(false)}
                      />
                    ))}
                  </div>
                )}

                <div className="notification-panel-footer">
                  <Link
                    to="/notifications"
                    onClick={() => setNotificationsOpen(false)}
                    className="notification-view-all"
                  >
                    {t('viewAllNotifications')}
                  </Link>
                </div>
              </div>
            )}
          </div>
          <div className="header-user-wrap" ref={userMenuRef}>
            <button
              type="button"
              className="header-user-button"
              aria-haspopup="menu"
              aria-expanded={userMenuOpen}
              aria-label={user?.full_name ?? t('systemUser')}
              onClick={() => { setNotificationsOpen(false); setUserMenuOpen((open) => !open) }}
            >
              <span className="header-user-avatar">
                {user?.avatar_url
                  ? <img src={user.avatar_url} alt="" />
                  : <UserRound size={19} aria-hidden="true" />}
              </span>
              <span className="header-user-copy">
                <strong>{user?.full_name ?? t('systemUser')}</strong>
                <small>{user ? t(localizedRole[user.role] ?? 'systemUser') : t('systemUser')}</small>
              </span>
              <ChevronDown size={15} aria-hidden="true" className="header-user-chevron" />
            </button>
            {userMenuOpen && (
              <div className="header-user-menu" role="menu" aria-label={t('profile')} dir={direction}>
                <div className="header-user-menu-profile">
                  <span className="header-user-menu-title">{t('profile')}</span>
                  <strong>{user?.full_name ?? t('systemUser')}</strong>
                  {user && <span>{user.email}</span>}
                  {user && <span>{t(localizedRole[user.role] ?? 'systemUser')}</span>}
                </div>
                <button type="button" role="menuitem" className="header-user-logout" onClick={() => void handleLogout()}>
                  <LogOut size={16} aria-hidden="true" />{t('logout')}
                </button>
              </div>
            )}
          </div>
          <LanguageSwitcher />
        </div>
      </header>

      {reportOpen && (
        <div
          className="modal-overlay"
          onMouseDown={(event) => {
            if (event.target === event.currentTarget) {
              closeReportForm()
            }
          }}
        >
          <section
            className="report-modal"
            dir={direction}
            role="dialog"
            aria-modal="true"
            aria-labelledby="report-title"
          >
            <div className="report-modal-heading">
              <div>
                <span className="report-icon">
                  <AlertCircle size={22} />
                </span>

                <h2 id="report-title">{t('reportProblem')}</h2>
                <p>{text('أرسل تفاصيل المشكلة لفريق الهندسة الطبية', 'Send issue details to the biomedical engineering team')}</p>
              </div>

              <button
                type="button"
                className="modal-close"
                onClick={closeReportForm}
                aria-label={text('إغلاق', 'Close')}
              >
                <X size={20} />
              </button>
            </div>

            <form className="report-form" onSubmit={submitTicket} noValidate>
              <label>
                {text('الجهاز المرتبط بالمشكلة', 'Related device')}
                <select required value={deviceId} onChange={(event) => { setDeviceId(event.target.value); setFormError('') }} disabled={devicesLoading || submitting}>
                  <option value="">{text('اختر الجهاز', 'Select a device')}</option>
                  {devices.map((device) => <option key={device.id} value={device.id}>{displayDeviceName(device.name, language)} — {device.device_code} — {displayDepartmentName(device.department_name, language)}</option>)}
                </select>
              </label>

              {devicesLoading && <p role="status" className="report-note">{text('جارٍ تحميل الأجهزة المتاحة...', 'Loading available devices...')}</p>}
              {!devicesLoading && devicesError && <p role="alert" className="report-note flex items-center justify-between gap-3">{text('تعذر تحميل قائمة الأجهزة.', 'Could not load the device list.')}<button type="button" className="font-bold text-teal-800 underline" onClick={() => setDevicesRetryKey((key) => key + 1)}>{t('retry')}</button></p>}
              {!devicesLoading && !devicesError && devices.length === 0 && <p role="status" className="report-note">{text('لا توجد أجهزة متاحة للإبلاغ عنها ضمن نطاق حسابك.', 'No devices are available to report within your account scope.')}</p>}

              <label>
                {text('نوع المشكلة', 'Issue category')}
                <select required value={category} onChange={(event) => { setCategory(event.target.value as TicketCategory | ''); setFormError('') }} disabled={submitting}>
                  <option value="">{text('اختر نوع المشكلة', 'Select issue category')}</option>
                  {TICKET_CATEGORIES.map((option) => <option key={option} value={option}>{displayTicketCategory(option, language)}</option>)}
                </select>
              </label>

              <label>
                {text('الأولوية', 'Priority')}
                <select value={priority} onChange={(event) => setPriority(event.target.value as TicketPriority)} disabled={submitting}>
                  {TICKET_PRIORITIES.map((option) => <option key={option} value={option}>{displayTicketPriority(option, language)}</option>)}
                </select>
              </label>

              <label>
                {text('وصف المشكلة', 'Problem description')}
                <textarea required maxLength={2000} rows={4} value={description}
                  onChange={(event) => { setDescription(event.target.value); setFormError('') }}
                  disabled={submitting} placeholder={text('اشرح المشكلة بوضوح...', 'Describe the problem clearly...')} />
                <span className="text-end text-[11px] font-normal text-slate-500">{description.length} / 2000 {text('حرف', 'chars')}</span>
              </label>

              <div className="space-y-2">
                <label className="flex cursor-pointer items-center justify-between gap-3 rounded-xl border border-dashed border-slate-300 bg-slate-50 px-3 py-3 text-xs font-bold text-slate-700 transition hover:border-teal-500 hover:bg-teal-50/50">
                  <span className="inline-flex items-center gap-2"><ImagePlus size={17} className="text-teal-700" aria-hidden="true" />{text('إرفاق صور (JPEG أو PNG، حتى ٣ صور)', 'Attach images (JPEG or PNG, up to 3)')}</span>
                  <span className="shrink-0 text-[11px] font-semibold text-slate-500">{selectedImages.length} / 3</span>
                  <input type="file" accept="image/jpeg,image/png" multiple onChange={selectTicketImages} disabled={submitting || selectedImages.length >= 3} className="ticket-image-input" />
                </label>
                {selectedImages.length > 0 && <div className="grid grid-cols-3 gap-2">
                  {selectedImages.map((image, index) => <figure key={`${image.file.name}-${index}`} className="relative overflow-hidden rounded-lg border border-slate-200 bg-white">
                    <img src={image.previewUrl} alt={text(`معاينة الصورة ${index + 1}`, `Image preview ${index + 1}`)} className="h-24 w-full object-cover" />
                    <button type="button" onClick={() => replaceSelectedImages(selectedImages.filter((_, imageIndex) => imageIndex !== index))} disabled={submitting} aria-label={text(`إزالة الصورة ${index + 1}`, `Remove image ${index + 1}`)} className="absolute end-1 top-1 grid h-7 w-7 place-items-center rounded-full bg-slate-950/75 text-white hover:bg-slate-950 disabled:opacity-50"><X size={14} aria-hidden="true" /></button>
                    <figcaption className="truncate px-2 py-1 text-[10px] text-slate-600" title={image.file.name}>{image.file.name}</figcaption>
                  </figure>)}
                </div>}
              </div>

              {formError && <p role="alert" className="report-note border border-rose-200 bg-rose-50 text-rose-800">{formError}</p>}
              {success && <p role="status" className={`report-note border ${attachmentUploadWarning ? 'border-amber-200 bg-amber-50 text-amber-900' : 'border-emerald-200 bg-emerald-50 text-emerald-800'}`}>{attachmentUploadWarning ? text('تم إنشاء البلاغ، لكن تعذر رفع بعض الصور. يمكنك المحاولة من صفحة تفاصيل البلاغ.', 'Ticket created, but some images failed to upload. You can retry from the ticket details page.') : text('تم إرسال البلاغ بنجاح، جارٍ فتح صفحة التفاصيل...', 'Ticket submitted successfully, opening details...')}</p>}
              <div className="report-note">{text('يُرسل هذا البلاغ من واجهة الويب باسم حسابك الحالي، وتُحدد بيانات المبلّغ ونطاقه تلقائيًا.', 'This ticket is submitted from the web interface under your current account; reporter and hospital scope are attached automatically.')}</div>

              <div className="flex gap-2">
                <button type="submit" className="report-submit" disabled={submitting || devicesLoading || devicesError || devices.length === 0 || success}>
                  {submitting ? text('جارٍ إرسال البلاغ...', 'Submitting ticket...') : text('إرسال البلاغ', 'Submit ticket')}
                </button>
                <button type="button" className="report-cancel flex-1" onClick={closeReportForm} disabled={submitting}>{t('cancel')}</button>
              </div>
            </form>
          </section>
        </div>
      )}
    </>
  )
}

export default Header
