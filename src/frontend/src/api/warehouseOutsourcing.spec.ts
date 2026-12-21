import { beforeEach, expect, it, vi } from 'vitest'
import { apiClient } from './request'
import { fetchTubeOrder, findTubeAction } from './tubeOutsourcing'
import { fetchTubeReceiptPreview, findTubeReceipt } from './tubeReceipts'

vi.mock('./request', () => ({ apiClient: { get: vi.fn(), defaults: { baseURL: 'http://localhost:8000' } } }))
beforeEach(() => {
  vi.resetAllMocks()
  vi.mocked(apiClient.get).mockResolvedValue({ data: { data: {} }, headers: {} })
})

it('管材详情、入库预览及原请求回查带仓库范围，保留超时配置', async () => {
  await fetchTubeOrder('order/1', true)
  expect(apiClient.get).toHaveBeenLastCalledWith('/api/v1/tube-outsourcing-orders/order%2F1/', { timeout: 15000, params: { warehouse_stage: 'all' } })
  await fetchTubeReceiptPreview('order/1', true)
  expect(apiClient.get).toHaveBeenLastCalledWith('/api/v1/tube-outsourcing-orders/order%2F1/receipt-preview/', { timeout: 15000, params: { warehouse_stage: 'all' } })
  await findTubeAction('order/1', 'request/1', true)
  expect(apiClient.get).toHaveBeenLastCalledWith('/api/v1/tube-outsourcing-orders/order%2F1/action-by-request/request%2F1/', { timeout: 15000, params: { warehouse_stage: 'all' } })
  await findTubeReceipt('order/1', 'request/1', true)
  expect(apiClient.get).toHaveBeenLastCalledWith('/api/v1/tube-outsourcing-orders/order%2F1/receipt-by-request/request%2F1/', { timeout: 15000, params: { warehouse_stage: 'all' } })
})
