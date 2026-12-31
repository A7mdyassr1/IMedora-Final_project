
import { lazy, Suspense } from 'react'
import {
  createBrowserRouter,
  createRoutesFromElements,
  RouterProvider,
  Route,
  Navigate,
} from 'react-router-dom'

import LoadingState, { AppLoader } from '../../components/ui/loading-state'
import PageError from '../../components/ui/PageError'
import DashboardLayout from '../../components/layout/DashboardLayout'
import DashboardPage from '../../pages/Dashboard/DashboardPage'
import DevicesPage from '../../features/devices/pages/DevicesPage'
import DeviceProfilePage from '../../features/devices/pages/DeviceProfilePage'
import DeviceFormPage from '../../features/devices/pages/DeviceFormPage'
import MaintenanceDashboardPage from '../../features/maintenance/dashboard/pages/MaintenanceDashboardPage'
import MaintenanceSchedulesPage from '../../features/maintenance/schedules/pages/MaintenanceSchedulesPage'
import MaintenanceRecordsPage from '../../features/maintenance/records/pages/MaintenanceRecordsPage'
import LoginPage from '../../pages/Login/LoginPage'
import ProtectedRoute from '../../features/auth/components/ProtectedRoute'
import { useLanguage } from '../../locales/languageStore'
import type { TranslationKey } from '../../locales/translations'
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
const CatalogPage = lazy(() => import('../../features/settings/pages/CatalogPage'))
const ImportPage = lazy(() => import('../../features/settings/pages/ImportPage'))
const AuditLogPage = lazy(() => import('../../features/settings/pages/AuditLogPage'))

const ContractsPage = lazy(() => import('../../features/contracts/pages/ContractsPage'))
const ContractFormPage = lazy(() => import('../../features/contracts/pages/ContractFormPage'))
const ContractDetailsPage = lazy(() => import('../../features/contracts/pages/ContractDetailsPage'))
const ProtocolTemplatePage = lazy(() => import('../../features/contracts/pages/ProtocolTemplatePage'))
const CompaniesPage = lazy(() => import('../../features/contracts/pages/CompaniesPage'))
const CompanyDetailsPage = lazy(() => import('../../features/contracts/pages/CompanyDetailsPage'))

function PageLoading({ page }: { page?: TranslationKey }) {
  const { language, t } = useLanguage()
  return <div dir={getLanguageDirection(language)}><LoadingState variant="page" label={[t('loadingPage'), page && t(page)].filter(Boolean).join(' ')} /></div>
}

function FirstLoading() {
  const { language, t } = useLanguage()
  return <div dir={getLanguageDirection(language)}><AppLoader label={t('loadingPage')} /></div>
}

// A data router: a page can ask before it is left with unsaved changes (useBlocker), and a page that fails is replaced
// by PageError - inside the dashboard layout, so the sidebar and the header keep working.
const router = createBrowserRouter(createRoutesFromElements(
      <Route errorElement={<PageError fullScreen />}>
        {/* Public: also shown to signed-in users. Its Login link opens the dashboard for them (LoginPage). */}
        <Route
          path="/"
          element={
            <Suspense fallback={<FirstLoading />}>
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
          <Route errorElement={<PageError />}>
          <Route path="dashboard" element={<DashboardPage />} />

          <Route path="devices" element={<DevicesPage />} />
          <Route path="devices/new" element={<DeviceFormPage />} />
          <Route path="devices/:deviceId/edit" element={<DeviceFormPage />} />
          <Route path="devices/:deviceId" element={<DeviceProfilePage />} />

          <Route path="maintenance" element={<MaintenanceDashboardPage />} />
          <Route path="maintenance/schedules" element={<MaintenanceSchedulesPage />} />
          <Route path="maintenance/records" element={<MaintenanceRecordsPage />} />
          <Route path="maintenance/contracts" element={<Suspense fallback={<PageLoading />}><ContractsPage /></Suspense>} />
          <Route path="maintenance/contracts/new" element={<Suspense fallback={<PageLoading />}><ContractFormPage /></Suspense>} />
          <Route path="maintenance/contracts/template" element={<Suspense fallback={<PageLoading />}><ProtocolTemplatePage /></Suspense>} />
          <Route path="maintenance/contracts/:contractId" element={<Suspense fallback={<PageLoading />}><ContractDetailsPage /></Suspense>} />
          <Route path="maintenance/contracts/:contractId/edit" element={<Suspense fallback={<PageLoading />}><ContractFormPage /></Suspense>} />
          <Route path="maintenance/companies" element={<Suspense fallback={<PageLoading />}><CompaniesPage /></Suspense>} />
          <Route path="maintenance/companies/:companyId" element={<Suspense fallback={<PageLoading />}><CompanyDetailsPage /></Suspense>} />

          <Route
            path="tickets"
            element={
              <Suspense fallback={<PageLoading />}>
                <TicketsPage />
              </Suspense>
            }
          />

          <Route
            path="tickets/:ticketId"
            element={
              <Suspense fallback={<PageLoading />}>
                <TicketDetailsPage />
              </Suspense>
            }
          />

          <Route
            path="risk-management"
            element={
              <Suspense fallback={<PageLoading />}>
                <RiskManagementPage />
              </Suspense>
            }
          />

          <Route
            path="risk-management/assessments/new"
            element={
              <Suspense fallback={<PageLoading />}>
                <RiskAssessmentFormPage />
              </Suspense>
            }
          />

          <Route
            path="risk-management/assessments/:assessmentId"
            element={
              <Suspense fallback={<PageLoading />}>
                <RiskAssessmentDetailsPage />
              </Suspense>
            }
          />

          <Route
            path="risk-management/devices/:deviceId"
            element={
              <Suspense fallback={<PageLoading />}>
                <RiskDeviceHistoryPage />
              </Suspense>
            }
          />

          <Route
            path="inventory"
            element={
              <Suspense fallback={<PageLoading />}>
                <InventoryPage />
              </Suspense>
            }
          />

          <Route
            path="inventory/parts"
            element={
              <Suspense fallback={<PageLoading />}>
                <PartsListPage />
              </Suspense>
            }
          />

          <Route path="inventory/parts/:partId" element={<Suspense fallback={<PageLoading />}><PartDetailsPage /></Suspense>} />
          <Route path="inventory/movements" element={<Suspense fallback={<PageLoading />}><MovementsPage /></Suspense>} />
          <Route path="inventory/purchase-list" element={<Suspense fallback={<PageLoading />}><PurchaseListPage /></Suspense>} />
          <Route path="inventory/counts" element={<Suspense fallback={<PageLoading />}><StockCountsPage /></Suspense>} />
          <Route path="inventory/counts/new" element={<Suspense fallback={<PageLoading />}><StockCountPage key="new" /></Suspense>} />
          <Route path="inventory/counts/:countId" element={<Suspense fallback={<PageLoading />}><StockCountPage /></Suspense>} />

          <Route
            path="quality-assurance"
            element={
              <Suspense fallback={<PageLoading />}>
                <QualityAssurancePage />
              </Suspense>
            }
          />

          <Route
            path="quality-assurance/new"
            element={
              <Suspense fallback={<PageLoading />}>
                <QARecordFormPage />
              </Suspense>
            }
          />
<Route
  path="quality-assurance/records/new"
  element={
    <Suspense fallback={<PageLoading />}>
      <QARecordFormPage />
    </Suspense>
  }
/>
          <Route
            path="quality-assurance/records/:recordId"
            element={
              <Suspense fallback={<PageLoading />}>
                <QARecordDetailsPage />
              </Suspense>
            }
          />

          <Route
            path="notifications"
            element={
              <Suspense fallback={<PageLoading />}>
                <NotificationsPage />
              </Suspense>
            }
          />

          <Route
            path="attachments"
            element={
              <Suspense fallback={<PageLoading />}>
                <AttachmentsPage />
              </Suspense>
            }
          />

          <Route
            path="analytics"
            element={
              <Suspense fallback={<PageLoading />}>
                <AnalyticsPage />
              </Suspense>
            }
          />

          <Route
            path="ai-assistant"
            element={
              <Suspense fallback={<PageLoading />}>
                <AiAssistantPage />
              </Suspense>
            }
          />

          <Route path="users" element={<Suspense fallback={<PageLoading page="users" />}><UsersPage /></Suspense>} />
          <Route path="technicians" element={<Suspense fallback={<PageLoading page="technicians" />}><TechniciansPage /></Suspense>} />
          <Route path="settings" element={<Suspense fallback={<PageLoading page="settings" />}><SettingsPage /></Suspense>} />
          <Route path="admin/organization" element={<Suspense fallback={<PageLoading page="organizationAdmin" />}><OrganizationAdminPage /></Suspense>} />
          <Route path="admin/catalog" element={<Suspense fallback={<PageLoading page="catalog" />}><CatalogPage /></Suspense>} />
          <Route path="admin/import" element={<Suspense fallback={<PageLoading page="dataImport" />}><ImportPage /></Suspense>} />
          <Route path="admin/audit" element={<Suspense fallback={<PageLoading page="auditLog" />}><AuditLogPage /></Suspense>} />
          </Route>
        </Route>

        <Route path="*" element={<Navigate to="/dashboard" replace />} />
      </Route>,
))

function AppRouter() {
  return <RouterProvider router={router} />
}

export default AppRouter
