import { Check, ChevronDown, Languages } from 'lucide-react'
import { getLanguageDirection } from '../locales/direction.utils'
import { useLanguage } from '../locales/languageStore'
import type { Language } from '../locales/translations'
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItemIndicator, DropdownMenuRadioGroup, DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from './ui/dropdown-menu'

const options: { value: Language; name: string; badge: string }[] = [
  { value: 'ar', name: 'العربية', badge: 'ع' },
  { value: 'en', name: 'English', badge: 'EN' },
]

/** The one language selector: landing page, sign-in page and dashboard. Its sizes there are set by their own styles. */
export default function LanguageSwitcher() {
  const { language, setLanguage, text } = useLanguage()

  return (
    <div className="language-control">
      {/* Not modal: a modal menu locks the page's scrolling, which moves the layout. */}
      <DropdownMenu modal={false} dir={getLanguageDirection(language)}>
        <DropdownMenuTrigger
          className="language-switcher"
          aria-label={text('اختيار اللغة، الحالية العربية', 'Choose language, currently English')}
        >
          <Languages size={16} className="language-icon" aria-hidden="true" />
          <span>{options.find((option) => option.value === language)?.name}</span>
          <ChevronDown size={16} className="language-chevron" aria-hidden="true" />
        </DropdownMenuTrigger>
        <DropdownMenuContent className="language-menu" align="end">
          <DropdownMenuRadioGroup value={language} onValueChange={(value) => setLanguage(value as Language)}>
            {options.map(({ value, name, badge }) => (
              <DropdownMenuRadioItem key={value} value={value} lang={value} textValue={name} className="language-option">
                <span className="language-badge" aria-hidden="true">{badge}</span>
                <span className="language-name">{name}</span>
                <DropdownMenuItemIndicator><Check size={16} aria-hidden="true" /></DropdownMenuItemIndicator>
              </DropdownMenuRadioItem>
            ))}
          </DropdownMenuRadioGroup>
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  )
}
