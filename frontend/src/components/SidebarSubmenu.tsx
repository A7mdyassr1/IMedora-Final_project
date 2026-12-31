import { useEffect, useId, useRef, useState, type ComponentType } from 'react'
import { createPortal } from 'react-dom'
import { NavLink, useLocation } from 'react-router-dom'
import { ChevronDown, type LucideProps } from 'lucide-react'

import { useLanguage } from '../locales/languageStore'
import { isInside, readOpenGroups, saveOpenGroup } from './sidebarState'

export interface SidebarSubmenuItem {
  title: string
  path: string
  /** Current only on this exact address (a page whose address other pages start with). */
  end?: boolean
}

interface SidebarSubmenuProps {
  id: string
  title: string
  icon: ComponentType<LucideProps>
  items: SidebarSubmenuItem[]
  collapsed: boolean
  onNavigate: () => void
}

/** Below this width the sidebar is a full-width drawer, never icons only (Sidebar.css). */
const DESKTOP = '(min-width: 901px)'

/** A sidebar group that opens in place, or as a flyout beside the icons-only sidebar. */
export default function SidebarSubmenu({ id, title, icon: Icon, items, collapsed, onNavigate }: SidebarSubmenuProps) {
  const { language } = useLanguage()
  const { pathname } = useLocation()
  const panelId = useId()
  const button = useRef<HTMLButtonElement>(null)
  const flyout = useRef<HTMLDivElement>(null)
  const hasCurrent = items.some((item) => isInside(pathname, item))

  const [open, setOpen] = useState(() => hasCurrent || readOpenGroups()[id] === true)
  const [seenPath, setSeenPath] = useState(pathname)
  if (seenPath !== pathname) {
    // Arriving at a page of the group opens it; it can still be closed by hand on that page.
    setSeenPath(pathname)
    if (hasCurrent) setOpen(true)
  }

  const [desktop, setDesktop] = useState(() => window.matchMedia(DESKTOP).matches)
  useEffect(() => {
    const media = window.matchMedia(DESKTOP)
    const update = () => setDesktop(media.matches)
    media.addEventListener('change', update)
    return () => media.removeEventListener('change', update)
  }, [])

  const iconsOnly = collapsed && desktop
  const [flyoutAt, setFlyoutAt] = useState<{ top: number; side: number } | null>(null)
  const flyoutOpen = iconsOnly && flyoutAt !== null

  useEffect(() => {
    if (!flyoutOpen) return
    flyout.current?.querySelector<HTMLElement>('a')?.focus()
    function onPointer(event: PointerEvent) {
      const target = event.target as Node
      if (!flyout.current?.contains(target) && !button.current?.contains(target)) setFlyoutAt(null)
    }
    function close() { setFlyoutAt(null) }
    document.addEventListener('pointerdown', onPointer)
    window.addEventListener('resize', close)
    return () => {
      document.removeEventListener('pointerdown', onPointer)
      window.removeEventListener('resize', close)
    }
  }, [flyoutOpen])

  function toggle() {
    if (iconsOnly) {
      if (flyoutAt) { setFlyoutAt(null); return }
      const box = button.current!.getBoundingClientRect()
      const height = items.length * 40 + 56
      setFlyoutAt({
        top: Math.max(8, Math.min(box.top, window.innerHeight - height - 8)),
        side: language === 'ar' ? window.innerWidth - box.left + 14 : box.right + 14,
      })
      return
    }
    setOpen(!open)
    saveOpenGroup(id, !open)
  }

  function onFlyoutKey(event: React.KeyboardEvent) {
    const links = [...(flyout.current?.querySelectorAll<HTMLElement>('a') ?? [])]
    const at = links.indexOf(document.activeElement as HTMLElement)
    if (event.key === 'Escape' || event.key === 'Tab') {
      event.preventDefault()
      event.stopPropagation()
      setFlyoutAt(null)
      button.current?.focus()
    } else if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      links[(at + (event.key === 'ArrowDown' ? 1 : links.length - 1)) % links.length]?.focus()
    }
  }

  const links = items.map((item) => (
    <NavLink
      key={item.path}
      to={item.path}
      end={item.end}
      onClick={() => { setFlyoutAt(null); onNavigate() }}
      className={({ isActive }) => `sidebar-sub-link ${isActive ? 'active' : ''}`}
    >
      <span className="sidebar-sub-link-marker" aria-hidden="true" />
      <span className="sidebar-sub-link-label">{item.title}</span>
    </NavLink>
  ))
  const expanded = iconsOnly ? flyoutOpen : open

  return (
    <div className="sidebar-submenu">
      <button
        ref={button}
        type="button"
        className={`sidebar-link sidebar-submenu-toggle ${hasCurrent ? 'has-current' : ''}`}
        aria-expanded={expanded}
        aria-controls={panelId}
        aria-label={iconsOnly ? title : undefined}
        title={iconsOnly ? title : undefined}
        onClick={toggle}
      >
        <span className="sidebar-link-icon"><Icon size={20} aria-hidden="true" /></span>
        <span className="sidebar-link-label">{title}</span>
        <ChevronDown className="sidebar-submenu-chevron" size={18} aria-hidden="true" />
      </button>

      {!iconsOnly && (
        <div id={panelId} className={`sidebar-submenu-panel ${open ? 'is-open' : ''}`} inert={!open}>
          <div className="sidebar-submenu-clip"><div className="sidebar-sub-links">{links}</div></div>
        </div>
      )}

      {flyoutOpen && createPortal(
        <div
          ref={flyout}
          id={panelId}
          role="group"
          aria-label={title}
          className="sidebar-flyout"
          dir={language === 'ar' ? 'rtl' : 'ltr'}
          style={{ top: flyoutAt.top, insetInlineStart: flyoutAt.side }}
          onKeyDown={onFlyoutKey}
        >
          <p className="sidebar-flyout-title">{title}</p>
          {links}
        </div>,
        document.body,
      )}
    </div>
  )
}
