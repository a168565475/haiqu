import { describe, expect, it } from 'vitest'
import { resolveSafeRedirect } from './loginRedirect'

describe('登录回跳地址', () => {
  it.each(['/kb/', '/kb/#/album', '/kb/files?q=%E9%99%84%E4%BB%B6#page', '/customers?tab=mine'])(
    '保留站内目标 %s', path => expect(resolveSafeRedirect(path)).toBe(path),
  )

  it.each([
    '//evil.com', '/kb\\..', 'https://evil.com', '/kb/\nfoo', '/kb/%5c..', '/kb/%0a',
    '/kb/../api/', '/kb/%2e%2e/admin/', '/kb/dir/./foo', '/kb/%', '/kb/x%23/../../login',
    '/login', '/auth/error', '/api/auth/me/', '/admin/', ['/kb/', '/customers'], null,
  ])('拒绝外部、异常及循环目标 %j', path => {
    expect(resolveSafeRedirect(path)).toBe('/')
  })
})
