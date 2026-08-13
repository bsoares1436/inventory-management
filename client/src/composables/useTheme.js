import { ref, watch } from 'vue'

const STORAGE_KEY = 'theme'

// Explicit choice wins; otherwise follow the OS.
const stored = localStorage.getItem(STORAGE_KEY)
const isDark = ref(
  stored ? stored === 'dark' : window.matchMedia('(prefers-color-scheme: dark)').matches
)

const apply = (dark) => {
  document.documentElement.dataset.theme = dark ? 'dark' : 'light'
}

apply(isDark.value)
watch(isDark, (dark) => {
  apply(dark)
  localStorage.setItem(STORAGE_KEY, dark ? 'dark' : 'light')
})

// Keep following the OS until the user picks a side.
window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', (event) => {
  if (!localStorage.getItem(STORAGE_KEY)) isDark.value = event.matches
})

export function useTheme() {
  return {
    isDark,
    toggleTheme: () => { isDark.value = !isDark.value }
  }
}
