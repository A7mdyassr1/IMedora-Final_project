
import { NavLink } from 'react-router-dom'
import { Fragment, type ComponentType } from 'react'
import {
  BadgeCheck,
  Bell,
  Building2,
  ChartColumn,
  ChevronLeft,
  ChevronRight,
  ClipboardList,
  Hospital,
  LayoutDashboard,
  Monitor,
  Package,
  Paperclip,
  Settings,
  ShieldAlert,
  UserCog,
  UsersRound,
  Wrench,
  type LucideProps,
} from 'lucide-react'

import AssistantRobotLineIcon from '../features/ai-assistant/components/AssistantRobotLineIcon'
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
  icon: ComponentType<LucideProps>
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
      { title: 'لوحة التحكم', path: '/dashboard', icon: LayoutDashboard },
    ],
  },
  {
    title: 'إدارة الأجهزة والصيانة',
    items: [
      { title: 'الأجهزة الطبية', path: '/devices', icon: Monitor },
      {
        title: 'إدارة الصيانة',
        path: '/maintenance',
        icon: Wrench,
        children: [
          { title: 'جداول الصيانة', path: '/maintenance/schedules' },
          { title: 'سجلات الصيانة', path: '/maintenance/records' },
        ],
      },
      { title: 'طلبات الصيانة', path: '/tickets', icon: ClipboardList },
      { title: 'الفنيون', path: '/technicians', icon: UserCog },
      { title: 'المخزون وقطع الغيار', path: '/inventory', icon: Package },
    ],
  },
  {
    title: 'الجودة والمتابعة',
    items: [
      { title: 'إدارة المخاطر', path: '/risk-management', icon: ShieldAlert },
      { title: 'ضمان الجودة', path: '/quality-assurance', icon: BadgeCheck },
      { title: 'المرفقات', path: '/attachments', icon: Paperclip },
      { title: 'التقارير والتحليلات', path: '/analytics', icon: ChartColumn },
    ],
  },
  {
    title: 'إدارة النظام',
    items: [
      { title: 'الإشعارات', path: '/notifications', icon: Bell },
      { title: 'المساعد الذكي', path: '/ai-assistant', icon: AssistantRobotLineIcon },
      { title: 'المستخدمون والصلاحيات', path: '/users', icon: UsersRound },
      { title: 'الإعدادات', path: '/settings', icon: Settings },
      { title: 'إدارة المؤسسة', path: '/admin/organization', icon: Building2 },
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
            <Hospital size={32} aria-hidden="true" />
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
              <ChevronLeft size={18} aria-hidden="true" />
            ) : (
              <ChevronRight size={18} aria-hidden="true" />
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
                          <Icon size={20} aria-hidden="true" />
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
