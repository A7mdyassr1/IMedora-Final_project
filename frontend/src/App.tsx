
import { LucideProvider } from 'lucide-react'
import AppRouter from './app/router/AppRouter'
import { AuthProvider } from './features/auth/context/AuthProvider'
import { LanguageProvider } from './locales/LanguageContext'
import { PreferencesProvider } from './features/settings/context/PreferencesProvider'

function App() {
  return (
    // One stroke for every icon, whatever its size.
    <LucideProvider strokeWidth={1.6} absoluteStrokeWidth>
    <LanguageProvider>
      <PreferencesProvider>
        <AuthProvider>
          <AppRouter />
        </AuthProvider>
      </PreferencesProvider>
    </LanguageProvider>
    </LucideProvider>
  )
}

export default App
