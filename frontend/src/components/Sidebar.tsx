
import { NavLink } from 'react-router-dom'
import { Fragment } from 'react'
import {
  Dashboard,
  Computer,
  Tools,
  ClipboardCheck,
  Group,
  Box,
  Attachment,
  ShieldCheck,
  BadgeCheck,
  StatsUpSquare,
  Bell,
  Settings,
  Sparks,
  Building,
  NavArrowLeft,
  NavArrowRight,
} from 'iconoir-react'

import { useAuth } from '../features/auth/context/AuthContext'
import { useLanguage } from '../locales/languageStore'
import type { TranslationKey } from '../locales/translations'
import { displayHospitalName } from '../locales/displayLabels'
import { canManageSystemSettings, canManageTechnicians, canManageUsers } from '../features/adminPermissions'
import './Sidebar.css'

interface SidebarProps {
  collapsed: boolean
  mobileOpen: boolean
  onToggle: () => void
  onClose: () => void
}

interface SidebarSubItem {
  title: string
  path: string
}

interface SidebarMenuItem {
  title: string
  path: string
  icon: typeof Dashboard
  children?: SidebarSubItem[]
}

interface SidebarMenuGroup {
  title: string
  items: SidebarMenuItem[]
}

const menuGroups: SidebarMenuGroup[] = [
  {
    title: 'الرئيسية',
    items: [
      { title: 'لوحة التحكم', path: '/dashboard', icon: Dashboard },
    ],
  },
  {
    title: 'إدارة الأجهزة والصيانة',
    items: [
      { title: 'الأجهزة الطبية', path: '/devices', icon: Computer },
      {
        title: 'إدارة الصيانة',
        path: '/maintenance',
        icon: Tools,
        children: [
          { title: 'جداول الصيانة', path: '/maintenance/schedules' },
          { title: 'سجلات الصيانة', path: '/maintenance/records' },
        ],
      },
      { title: 'طلبات الصيانة', path: '/tickets', icon: ClipboardCheck },
      { title: 'الفنيون', path: '/technicians', icon: Group },
      { title: 'المخزون وقطع الغيار', path: '/inventory', icon: Box },
    ],
  },
  {
    title: 'الجودة والمتابعة',
    items: [
      { title: 'إدارة المخاطر', path: '/risk-management', icon: ShieldCheck },
      { title: 'ضمان الجودة', path: '/quality-assurance', icon: BadgeCheck },
      { title: 'المرفقات', path: '/attachments', icon: Attachment },
      { title: 'التقارير والتحليلات', path: '/analytics', icon: StatsUpSquare },
    ],
  },
  {
    title: 'إدارة النظام',
    items: [
      { title: 'الإشعارات', path: '/notifications', icon: Bell },
      { title: 'المساعد الذكي', path: '/ai-assistant', icon: Sparks },
      { title: 'المستخدمون والصلاحيات', path: '/users', icon: Group },
      { title: 'الإعدادات', path: '/settings', icon: Settings },
      { title: 'إدارة المؤسسة', path: '/admin/organization', icon: Building },
    ],
  },
]

const navGroupKeys: TranslationKey[] = ['navMain', 'navOperations', 'navQuality', 'navSystem']
const navPathKeys: Record<string, TranslationKey> = {
  '/dashboard': 'dashboard', '/devices': 'devices', '/maintenance': 'maintenance',
  '/maintenance/schedules': 'schedules', '/maintenance/records': 'records',
  '/tickets': 'tickets', '/technicians': 'technicians', '/inventory': 'inventory', '/risk-management': 'risks',
  '/quality-assurance': 'quality', '/attachments': 'attachments', '/analytics': 'analytics',
  '/notifications': 'notifications', '/ai-assistant': 'assistant', '/users': 'users', '/settings': 'settings',
  '/admin/organization': 'organizationAdmin',
}

function Sidebar({
  collapsed,
  mobileOpen,
  onToggle,
  onClose,
}: SidebarProps) {
  const { user } = useAuth()
  const { language, t } = useLanguage()
  const visibleMenuGroups = menuGroups.map((group, groupIndex) => ({
    ...group,
    groupIndex,
    items: group.items.filter((item) =>
      (item.path !== '/risk-management' || user?.role !== 'department_user') &&
      (item.path !== '/users' || canManageUsers(user?.role)) &&
      (item.path !== '/technicians' || canManageTechnicians(user?.role)) &&
      (item.path !== '/admin/organization' || canManageSystemSettings(user?.role)) &&
      (item.path !== '/inventory' || ['admin', 'biomedical_engineer', 'technician'].includes(user?.role ?? '')) &&
      (item.path !== '/analytics' || ['admin', 'biomedical_engineer', 'technician'].includes(user?.role ?? '')) &&
      (item.path !== '/ai-assistant' || ['admin', 'biomedical_engineer', 'technician'].includes(user?.role ?? '')),
    ),
  })).filter((group) => group.items.length > 0)

  return (
    <>
      {mobileOpen && (
        <button
          className="sidebar-overlay"
          onClick={onClose}
          aria-label={t('closeMenu')}
        />
      )}

      <aside
        className={`app-sidebar ${collapsed ? 'is-collapsed' : ''} ${
          mobileOpen ? 'is-mobile-open' : ''
        }`}
        dir={language === 'ar' ? 'rtl' : 'ltr'}
      >
        <div className="sidebar-brand">
          <div className="hospital-logo">
            <Building width={34} height={34} strokeWidth={1.5} aria-hidden="true" />
          </div>

          <div className="hospital-brand-info">
            <h2>{user?.hospital_name ? displayHospitalName(user.hospital_name, language) : ''}</h2>
          </div>

          <button
            className="sidebar-collapse-btn"
            onClick={onToggle}
            aria-label={collapsed ? t('expandMenu') : t('collapseMenu')}
            title={collapsed ? t('expandMenu') : t('collapseMenu')}
          >
            {(language === 'ar' ? collapsed : !collapsed) ? (
              <NavArrowLeft width={18} height={18} />
            ) : (
              <NavArrowRight width={18} height={18} />
            )}
          </button>
        </div>

        <nav className="sidebar-navigation" aria-label={t('mainNavigation')}>
          {visibleMenuGroups.map((group) => (
            <section className="sidebar-group" key={group.title}>
              <h3 className="sidebar-group-title">{language === 'ar' ? group.title : t(navGroupKeys[group.groupIndex])}</h3>

              <div className="sidebar-links">
                {group.items.map((item) => {
                  const Icon = item.icon

                  return (
                    <Fragment key={item.path}>
                      <NavLink
                        key={item.path}
                        to={item.path}
                        end={item.path === '/dashboard' || item.path === '/maintenance'}
                        onClick={onClose}
                        title={collapsed ? (language === 'ar' ? item.title : t(navPathKeys[item.path] ?? 'dashboard')) : undefined}
                        className={({ isActive }) =>
                          `sidebar-link ${isActive ? 'active' : ''}`
                        }
                      >
                        <span className="sidebar-link-icon">
                          <Icon width={20} height={20} strokeWidth={1.6} />
                        </span>

                        <span className="sidebar-link-label">
                          {language === 'ar' ? item.title : t(navPathKeys[item.path] ?? 'dashboard')}
                        </span>
                      </NavLink>
                      {item.children && (
                        <div className="sidebar-sub-links">
                          {item.children.map((child) => (
                            <NavLink
                              key={child.path}
                              to={child.path}
                              onClick={onClose}
                              title={collapsed ? (language === 'ar' ? child.title : t(child.path.endsWith('schedules') ? 'schedules' : 'records')) : undefined}
                              className={({ isActive }) =>
                                `sidebar-sub-link ${isActive ? 'active' : ''}`
                              }
                            >
                              <span className="sidebar-sub-link-marker" aria-hidden="true" />
                              <span className="sidebar-sub-link-label">{language === 'ar' ? child.title : t(child.path.endsWith('schedules') ? 'schedules' : 'records')}</span>
                            </NavLink>
                          ))}
                        </div>
                      )}
                    </Fragment>
                  )
                })}
              </div>
            </section>
          ))}
        </nav>

      </aside>
    </>
  )
}

export default Sidebar
