import { Dispatch, SetStateAction, useEffect, useState } from 'react'

/**
 * React state hook backed by localStorage so user selections and inputs
 * survive page reloads seamlessly.
 */
export function usePersistedState<T>(
  key: string,
  defaultValue: T
): [T, Dispatch<SetStateAction<T>>] {
  const [value, setValue] = useState<T>(() => {
    try {
      const raw = localStorage.getItem(key)
      if (raw === null) return defaultValue
      return JSON.parse(raw) as T
    } catch {
      return defaultValue
    }
  })

  useEffect(() => {
    try {
      localStorage.setItem(key, JSON.stringify(value))
    } catch {
      // Ignore quota or storage restriction errors
    }
  }, [key, value])

  return [value, setValue]
}
