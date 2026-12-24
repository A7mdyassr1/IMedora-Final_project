
import AppRouter from './app/router/AppRouter'
import { AuthProvider } from './features/auth/context/AuthProvider'
import { LanguageProvider } from './locales/LanguageContext'
import { PreferencesProvider } from './features/settings/context/PreferencesProvider'

function App() {
  return (
    <LanguageProvider>
      <PreferencesProvider>
        <AuthProvider>
          <AppRouter />
        </AuthProvider>
      </PreferencesProvider>
    </LanguageProvider>
  )
}

export default App
