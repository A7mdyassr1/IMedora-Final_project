
import { useCallback, useEffect, useState } from 'react'
import { Outlet, useLocation } from 'react-router-dom'

import AssistantPanel from '../../features/ai-assistant/components/AssistantPanel'
import AssistantProvider from '../../features/ai-assistant/context/AssistantProvider'
import Sidebar from '../Sidebar'
import Header from './Header'
import { useLanguage } from '../../locales/languageStore'

function DashboardLayout() {
  const { language } = useLanguage()
  const location = useLocation()
  const [collapsed, setCollapsed] = useState(false)
  // The mobile menu belongs to the page it was opened on: it closes when the page changes.
  const [menuPath, setMenuPath] = useState<string | null>(null)
  const mobileOpen = menuPath === location.pathname
  const setMobileOpen = useCallback((open: boolean) => setMenuPath(open ? location.pathname : null), [location.pathname])

  useEffect(() => {
    function handleEscape(event: KeyboardEvent) {
      if (event.key === 'Escape') setMobileOpen(false)
    }
    document.addEventListener('keydown', handleEscape)
    return () => document.removeEventListener('keydown', handleEscape)
  }, [setMobileOpen])

  return (
    <AssistantProvider>
      <div
        className={`dashboard-shell
          ${collapsed ? 'sidebar-collapsed' : ''}
          ${mobileOpen ? 'sidebar-mobile-open' : ''}
        `}
        dir={language === 'ar' ? 'rtl' : 'ltr'}
      >
        <Sidebar
          collapsed={collapsed}
          mobileOpen={mobileOpen}
          onToggle={() => setCollapsed((previous) => !previous)}
          onClose={() => setMobileOpen(false)}
        />

        <div className="dashboard-main">
          <Header
            mobileOpen={mobileOpen}
            onMenuClick={() => setMobileOpen(!mobileOpen)}
          />

          <main className="dashboard-content">
            <Outlet />
          </main>
        </div>

        <AssistantPanel />
      </div>
    </AssistantProvider>
  )
}

export default DashboardLayout
