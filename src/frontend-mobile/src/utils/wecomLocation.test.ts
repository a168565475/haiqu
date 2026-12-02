import { afterEach, expect, it, vi } from 'vitest'
import { getCurrentPunchLocation } from './wecomLocation'
import { apiClient } from './request'

const signature = { corpId: 'corp', nonceStr: 'nonce', timestamp: 123, signature: 'test' }
function installSDK() {
  vi.spyOn(apiClient, 'post').mockResolvedValue({ data: { data: signature } })
  const sdk = { register: vi.fn(), getLocation: vi.fn() }
  window.ww = sdk
  return sdk
}
afterEach(() => { delete window.ww; vi.restoreAllMocks() })

it('企业微信使用本页签名、当次 GCJ-02 坐标，写请求只取经纬度', async () => {
  const sdk = installSDK()
  sdk.getLocation.mockResolvedValue({ longitude: 120, latitude: 29, accuracy: 5 })
  expect(await getCurrentPunchLocation()).toEqual({ longitude: 120, latitude: 29 })
  expect(sdk.getLocation).toHaveBeenCalledWith({ type: 'gcj02' })
  const config = sdk.register.mock.calls[0]![0]
  expect(config.jsApiList).toEqual(['getLocation'])
  expect(await config.getConfigSignature(window.location.href.split('#')[0])).toEqual(signature)
  expect(apiClient.post).toHaveBeenCalledTimes(1)
})
it('员工取消授权时返回可操作错误', async () => {
  installSDK().getLocation.mockRejectedValue({ errMsg: 'getLocation:cancel' })
  await expect(getCurrentPunchLocation()).rejects.toThrow('请允许企业微信使用手机定位')
})
