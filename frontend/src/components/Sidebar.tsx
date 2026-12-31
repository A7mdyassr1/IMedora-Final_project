
import { NavLink } from 'react-router-dom'
import type { ComponentType } from 'react'
import {
  BadgeCheck,
  Bell,
  Building2,
  ChartColumn,
  ChevronLeft,
  ChevronRight,
  ClipboardList,
  FileUp,
  Hospital,
  LayoutDashboard,
  Library,
  Monitor,
  Package,
  Paperclip,
  ScrollText,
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
import { canManageCatalog, canManageSystemSettings, canManageTechnicians, canManageUsers } from '../features/adminPermissions'
import { canReadMaintenance } from '../utils/maintenancePermissions'
import SidebarSubmenu from './SidebarSubmenu'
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
  key: TranslationKey
  end?: boolean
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
          { title: 'نظرة عامة', path: '/maintenance', key: 'maintenanceOverview', end: true },
          { title: 'جداول الصيانة', path: '/maintenance/schedules', key: 'schedules' },
          { title: 'سجلات الصيانة', path: '/maintenance/records', key: 'records' },
          { title: 'عقود الصيانة', path: '/maintenance/contracts', key: 'contracts' },
          { title: 'شركات الصيانة', path: '/maintenance/companies', key: 'companies' },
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
      { title: 'القوائم الأساسية', path: '/admin/catalog', icon: Library },
      { title: 'استيراد البيانات', path: '/admin/import', icon: FileUp },
      { title: 'سجل التدقيق', path: '/admin/audit', icon: ScrollText },
    ],
  },
]

/** The backend refuses everything on these pages to department users: the whole maintenance group and quality assurance. */
const STAFF_ONLY = new Set(['/maintenance', '/quality-assurance'])

const navGroupKeys: TranslationKey[] = ['navMain', 'navOperations', 'navQuality', 'navSystem']
const navPathKeys: Record<string, TranslationKey> = {
  '/dashboard': 'dashboard', '/devices': 'devices', '/maintenance': 'maintenance',
  '/tickets': 'tickets', '/technicians': 'technicians', '/inventory': 'inventory', '/risk-management': 'risks',
  '/quality-assurance': 'quality', '/attachments': 'attachments', '/analytics': 'analytics',
  '/notifications': 'notifications', '/ai-assistant': 'assistant', '/users': 'users', '/settings': 'settings',
  '/admin/organization': 'organizationAdmin', '/admin/catalog': 'catalog', '/admin/import': 'dataImport', '/admin/audit': 'auditLog',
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
      (!STAFF_ONLY.has(item.path) || (user ? canReadMaintenance(user.role) : false)) &&
      (item.path !== '/users' || canManageUsers(user?.role)) &&
      (item.path !== '/technicians' || canManageTechnicians(user?.role)) &&
      (!['/admin/organization', '/admin/audit'].includes(item.path) || canManageSystemSettings(user?.role)) &&
      (!['/admin/catalog', '/admin/import'].includes(item.path) || canManageCatalog(user?.role)) &&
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

                  const title = language === 'ar' ? item.title : t(navPathKeys[item.path] ?? 'dashboard')

                  if (item.children) {
                    return (
                      <SidebarSubmenu
                        key={item.path}
                        id={item.path}
                        title={title}
                        icon={Icon}
                        collapsed={collapsed}
                        onNavigate={onClose}
                        items={item.children.map((child) => ({
                          path: child.path, end: child.end, title: language === 'ar' ? child.title : t(child.key),
                        }))}
                      />
                    )
                  }

                  return (
                    <NavLink
                      key={item.path}
                      to={item.path}
                      end={item.path === '/dashboard'}
                      onClick={onClose}
                      title={collapsed ? title : undefined}
                      className={({ isActive }) =>
                        `sidebar-link ${isActive ? 'active' : ''}`
                      }
                    >
                      <span className="sidebar-link-icon">
                        <Icon size={20} aria-hidden="true" />
                      </span>

                      <span className="sidebar-link-label">{title}</span>
                    </NavLink>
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
