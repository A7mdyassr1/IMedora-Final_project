
import { lazy, Suspense } from 'react'
import {
  createBrowserRouter,
  RouterProvider,
  Routes,
  Route,
  Navigate,
} from 'react-router-dom'

import LoadingState, { AppLoader } from '../../components/ui/loading-state'
import DashboardLayout from '../../components/layout/DashboardLayout'
import DashboardPage from '../../pages/Dashboard/DashboardPage'
import DevicesPage from '../../features/devices/pages/DevicesPage'
import DeviceProfilePage from '../../features/devices/pages/DeviceProfilePage'
import DeviceFormPage from '../../features/devices/pages/DeviceFormPage'
import MaintenanceDashboardPage from '../../features/maintenance/dashboard/pages/MaintenanceDashboardPage'
import MaintenanceSchedulesPage from '../../features/maintenance/schedules/pages/MaintenanceSchedulesPage'
import MaintenanceRecordsPage from '../../features/maintenance/records/pages/MaintenanceRecordsPage'
import LoginPage from '../../pages/Login/LoginPage'
import { useAuth } from '../../features/auth/context/AuthContext'
import { useLanguage } from '../../locales/languageStore'
import { getLanguageDirection } from '../../locales/direction.utils'

const LandingPage = lazy(() => import('../../pages/Landing/LandingPage'))

const TicketsPage = lazy(() => import('../../features/tickets/pages/TicketsPage'))
const TicketDetailsPage = lazy(() => import('../../features/tickets/pages/TicketDetailsPage'))

const RiskManagementPage = lazy(() => import('../../features/risk-management/pages/RiskManagementPage'))
const RiskAssessmentFormPage = lazy(() => import('../../features/risk-management/pages/RiskAssessmentFormPage'))
const RiskAssessmentDetailsPage = lazy(() => import('../../features/risk-management/pages/RiskAssessmentDetailsPage'))
const RiskDeviceHistoryPage = lazy(() => import('../../features/risk-management/pages/RiskDeviceHistoryPage'))

const InventoryPage = lazy(() => import('../../features/inventory/pages/InventoryPage'))
const PartsListPage = lazy(() => import('../../features/inventory/pages/PartsListPage'))
const PartDetailsPage = lazy(() => import('../../features/inventory/pages/PartDetailsPage'))
const MovementsPage = lazy(() => import('../../features/inventory/pages/MovementsPage'))
const PurchaseListPage = lazy(() => import('../../features/inventory/pages/PurchaseListPage'))
const StockCountsPage = lazy(() => import('../../features/inventory/pages/StockCountsPage'))
const StockCountPage = lazy(() => import('../../features/inventory/pages/StockCountPage'))

const QualityAssurancePage = lazy(() => import('../../features/quality-assurance/pages/QualityAssurancePage'))
const QARecordFormPage = lazy(() => import('../../features/quality-assurance/pages/QARecordFormPage'))
const QARecordDetailsPage = lazy(() => import('../../features/quality-assurance/pages/QARecordDetailsPage'))

const NotificationsPage = lazy(() => import('../../features/notifications/pages/NotificationsPage'))
const AttachmentsPage = lazy(() => import('../../features/attachments/pages/AttachmentsPage'))
const AnalyticsPage = lazy(() => import('../../features/analytics/pages/AnalyticsPage'))
const AiAssistantPage = lazy(() => import('../../features/ai-assistant/pages/AiAssistantPage'))
const UsersPage = lazy(() => import('../../features/users/pages/UsersPage'))
const TechniciansPage = lazy(() => import('../../features/technicians/pages/TechniciansPage'))
const SettingsPage = lazy(() => import('../../features/settings/pages/SettingsPage'))
const OrganizationAdminPage = lazy(() => import('../../features/settings/pages/OrganizationAdminPage'))

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { isAuthenticated, isLoading } = useAuth()
  const { language, t } = useLanguage()

  if (isLoading) {
    return <div dir={getLanguageDirection(language)}><AppLoader label={t('checkingAuthentication')} /></div>
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />
  }

  return <>{children}</>
}

const ContractsPage = lazy(() => import('../../features/contracts/pages/ContractsPage'))
const ContractFormPage = lazy(() => import('../../features/contracts/pages/ContractFormPage'))
const ContractDetailsPage = lazy(() => import('../../features/contracts/pages/ContractDetailsPage'))
const ProtocolTemplatePage = lazy(() => import('../../features/contracts/pages/ProtocolTemplatePage'))
const CompaniesPage = lazy(() => import('../../features/contracts/pages/CompaniesPage'))
const CompanyDetailsPage = lazy(() => import('../../features/contracts/pages/CompanyDetailsPage'))

function AppRoutes() {
  const { language, t } = useLanguage()
  const loading = (label: string) => <div dir={getLanguageDirection(language)}><LoadingState variant="page" label={`${t('loadingPage')} ${label}`} /></div>
  return (
      <Routes>
        {/* Public: also shown to signed-in users. Its Login link opens the dashboard for them (LoginPage). */}
        <Route
          path="/"
          element={
            <Suspense fallback={<div dir={getLanguageDirection(language)}><AppLoader label={t('loadingPage')} /></div>}>
              <LandingPage />
            </Suspense>
          }
        />

        <Route path="/login" element={<LoginPage />} />

        <Route
          element={
            <ProtectedRoute>
              <DashboardLayout />
            </ProtectedRoute>
          }
        >
          <Route path="dashboard" element={<DashboardPage />} />

          <Route path="devices" element={<DevicesPage />} />
          <Route path="devices/new" element={<DeviceFormPage />} />
          <Route path="devices/:deviceId/edit" element={<DeviceFormPage />} />
          <Route path="devices/:deviceId" element={<DeviceProfilePage />} />

          <Route path="maintenance" element={<MaintenanceDashboardPage />} />
          <Route path="maintenance/schedules" element={<MaintenanceSchedulesPage />} />
          <Route path="maintenance/records" element={<MaintenanceRecordsPage />} />
          <Route path="maintenance/contracts" element={<Suspense fallback={loading(t('loadingPage'))}><ContractsPage /></Suspense>} />
          <Route path="maintenance/contracts/new" element={<Suspense fallback={loading(t('loadingPage'))}><ContractFormPage /></Suspense>} />
          <Route path="maintenance/contracts/template" element={<Suspense fallback={loading(t('loadingPage'))}><ProtocolTemplatePage /></Suspense>} />
          <Route path="maintenance/contracts/:contractId" element={<Suspense fallback={loading(t('loadingPage'))}><ContractDetailsPage /></Suspense>} />
          <Route path="maintenance/contracts/:contractId/edit" element={<Suspense fallback={loading(t('loadingPage'))}><ContractFormPage /></Suspense>} />
          <Route path="maintenance/companies" element={<Suspense fallback={loading(t('loadingPage'))}><CompaniesPage /></Suspense>} />
          <Route path="maintenance/companies/:companyId" element={<Suspense fallback={loading(t('loadingPage'))}><CompanyDetailsPage /></Suspense>} />

          <Route
            path="tickets"
            element={
              <Suspense fallback={loading(t('loadingPage'))}>
                <TicketsPage />
              </Suspense>
            }
          />

          <Route
            path="tickets/:ticketId"
            element={
              <Suspense fallback={loading(t('loadingPage'))}>
                <TicketDetailsPage />
              </Suspense>
            }
          />

          <Route
            path="risk-management"
            element={
              <Suspense fallback={loading(t('loadingPage'))}>
                <RiskManagementPage />
              </Suspense>
            }
          />

          <Route
            path="risk-management/assessments/new"
            element={
              <Suspense fallback={loading(t('loadingPage'))}>
                <RiskAssessmentFormPage />
              </Suspense>
            }
          />

          <Route
            path="risk-management/assessments/:assessmentId"
            element={
              <Suspense fallback={loading(t('loadingPage'))}>
                <RiskAssessmentDetailsPage />
              </Suspense>
            }
          />

          <Route
            path="risk-management/devices/:deviceId"
            element={
              <Suspense fallback={loading(t('loadingPage'))}>
                <RiskDeviceHistoryPage />
              </Suspense>
            }
          />

          <Route
            path="inventory"
            element={
              <Suspense fallback={loading(t('loadingPage'))}>
                <InventoryPage />
              </Suspense>
            }
          />

          <Route
            path="inventory/parts"
            element={
              <Suspense fallback={loading(t('loadingPage'))}>
                <PartsListPage />
              </Suspense>
            }
          />

          <Route path="inventory/parts/:partId" element={<Suspense fallback={loading(t('loadingPage'))}><PartDetailsPage /></Suspense>} />
          <Route path="inventory/movements" element={<Suspense fallback={loading(t('loadingPage'))}><MovementsPage /></Suspense>} />
          <Route path="inventory/purchase-list" element={<Suspense fallback={loading(t('loadingPage'))}><PurchaseListPage /></Suspense>} />
          <Route path="inventory/counts" element={<Suspense fallback={loading(t('loadingPage'))}><StockCountsPage /></Suspense>} />
          <Route path="inventory/counts/new" element={<Suspense fallback={loading(t('loadingPage'))}><StockCountPage key="new" /></Suspense>} />
          <Route path="inventory/counts/:countId" element={<Suspense fallback={loading(t('loadingPage'))}><StockCountPage /></Suspense>} />

          <Route
            path="quality-assurance"
            element={
              <Suspense fallback={loading(t('loadingPage'))}>
                <QualityAssurancePage />
              </Suspense>
            }
          />

          <Route
            path="quality-assurance/new"
            element={
              <Suspense fallback={loading(t('loadingPage'))}>
                <QARecordFormPage />
              </Suspense>
            }
          />
<Route
  path="quality-assurance/records/new"
  element={
    <Suspense fallback={loading(t('loadingPage'))}>
      <QARecordFormPage />
    </Suspense>
  }
/>
          <Route
            path="quality-assurance/records/:recordId"
            element={
              <Suspense fallback={loading(t('loadingPage'))}>
                <QARecordDetailsPage />
              </Suspense>
            }
          />

          <Route
            path="notifications"
            element={
              <Suspense fallback={loading(t('loadingPage'))}>
                <NotificationsPage />
              </Suspense>
            }
          />

          <Route
            path="attachments"
            element={
              <Suspense fallback={loading(t('loadingPage'))}>
                <AttachmentsPage />
              </Suspense>
            }
          />

          <Route
            path="analytics"
            element={
              <Suspense fallback={loading(t('loadingPage'))}>
                <AnalyticsPage />
              </Suspense>
            }
          />

          <Route
            path="ai-assistant"
            element={
              <Suspense fallback={loading(t('loadingPage'))}>
                <AiAssistantPage />
              </Suspense>
            }
          />

          <Route path="users" element={<Suspense fallback={loading(t('users'))}><UsersPage /></Suspense>} />
          <Route path="technicians" element={<Suspense fallback={loading(t('technicians'))}><TechniciansPage /></Suspense>} />
          <Route path="settings" element={<Suspense fallback={loading(t('settings'))}><SettingsPage /></Suspense>} />
          <Route path="admin/organization" element={<Suspense fallback={loading(t('organizationAdmin'))}><OrganizationAdminPage /></Suspense>} />
        </Route>

        <Route path="*" element={<Navigate to="/dashboard" replace />} />
      </Routes>
  )
}

// A data router, so that a page can ask before it is left with unsaved changes (useBlocker).
const router = createBrowserRouter([{ path: '*', element: <AppRoutes /> }])

function AppRouter() {
  return <RouterProvider router={router} />
}

export default AppRouter
