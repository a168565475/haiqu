import axios from 'axios'

const training = typeof window === 'undefined' ? undefined
  : (window as Window & { __HQ_TRAINING__?: { csrfCookieName: string } }).__HQ_TRAINING__

/** 与后端 CSRF_COOKIE_NAME 保持一致；同机跑两套 ERP 时可通过 VITE_CSRF_COOKIE_NAME 改名。 */
export const csrfCookieName = training?.csrfCookieName || import.meta.env.VITE_CSRF_COOKIE_NAME || 'csrftoken'

function resolveApiBaseUrl(): string {
  if (training) return window.location.origin
  const configuredUrl = import.meta.env.VITE_API_BASE_URL
    || (import.meta.env.DEV ? 'http://localhost:8000' : 'same-origin')

  if (configuredUrl === 'same-origin' && typeof window !== 'undefined') {
    return window.location.origin
  }

  if (!import.meta.env.DEV || typeof window === 'undefined') {
    return configuredUrl
  }

  try {
    const developmentUrl = new URL(configuredUrl)
    developmentUrl.hostname = window.location.hostname
    return developmentUrl.toString().replace(/\/$/, '')
  } catch {
    return configuredUrl
  }
}

export const apiClient = axios.create({
  baseURL: resolveApiBaseUrl(),
  timeout: 5000,
  withCredentials: true,
  withXSRFToken: true,
  xsrfCookieName: csrfCookieName,
  xsrfHeaderName: 'X-CSRFToken',
  headers: {
    Accept: 'application/json',
  },
})
