import { afterEach, expect, it, vi } from 'vitest'

afterEach(() => {
  vi.unstubAllEnvs()
  vi.resetModules()
})

it('uses the current site for production login requests without an API URL', async () => {
  vi.stubEnv('DEV', false)
  vi.stubEnv('VITE_API_BASE_URL', undefined)

  const { apiClient } = await import('./request')

  expect(apiClient.getUri({ url: '/api/auth/me/' })).toBe(`${window.location.origin}/api/auth/me/`)
})
