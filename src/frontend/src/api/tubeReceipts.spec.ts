import { beforeEach, describe, expect, it, vi } from 'vitest'
import { apiClient } from './request'
import * as tubeReceipts from './tubeReceipts'

vi.mock('./request', () => ({ apiClient: { get: vi.fn(), post: vi.fn() } }))
beforeEach(() => vi.resetAllMocks())

describe('委外总单回货预览接口契约', () => {
  it('预览读取唯一订单，所有目标仓库/库区/日期/经办人来自返回值', async () => {
    const data = { actor_name: '实际经办人', today: '2026-09-30', warehouses: [], zones: [] }
    vi.mocked(apiClient.get).mockResolvedValue({ data: { data } })
    expect(await tubeReceipts.fetchTubeReceiptPreview('order/1')).toEqual(data)
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/tube-outsourcing-orders/order%2F1/receipt-preview/', { timeout: 15000 })
    expect(apiClient.post).not.toHaveBeenCalled()
  })
  it('独立外发单的待回货、一次性确认和凭证回查接口已退役', () => {
    expect(Object.keys(tubeReceipts)).toEqual(['fetchTubeReceiptPreview'])
  })
  it('真实接口错误向上传递，不伪造成功或空结果', async () => {
    const error = new Error('拒绝访问'); vi.mocked(apiClient.get).mockRejectedValue(error)
    await expect(tubeReceipts.fetchTubeReceiptPreview('order-1')).rejects.toBe(error)
  })
})
