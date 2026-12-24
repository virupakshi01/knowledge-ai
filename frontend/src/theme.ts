import { useEffect, useState } from 'react'

export type Theme = 'light' | 'dark' | 'system'

const KEY = 'knowledge-ai-theme'

function apply(theme: Theme) {
  // "system" removes the attribute, so the CSS follows the operating system's setting.
  if (theme === 'system') document.documentElement.removeAttribute('data-theme')
  else document.documentElement.setAttribute('data-theme', theme)
}

// Apply the saved theme before React renders, so the page doesn't flash light first.
apply((localStorage.getItem(KEY) as Theme | null) ?? 'system')

export function useTheme() {
  const [theme, setTheme] = useState<Theme>(
    () => (localStorage.getItem(KEY) as Theme | null) ?? 'system',
  )

  useEffect(() => {
    apply(theme)
    localStorage.setItem(KEY, theme)
  }, [theme])

  // Light → dark → system → light …
  const next = () => setTheme((t) => (t === 'light' ? 'dark' : t === 'dark' ? 'system' : 'light'))
  return { theme, next }
}
