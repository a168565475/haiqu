import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createFinishedReceipt, fetchFinishedReceiptOptions, fetchFinishedReceiptPreview } from './finishedReceipts'

const request = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))
vi.mock('@/utils/request', () => ({ apiClient: request }))
beforeEach(() => vi.resetAllMocks())
describe('成品入库接口契约', () => {
  it('预览按当前计划读取并保留服务端额度和ETag', async () => {
    const data = { schedule_product_id: 'plan', etag: '"one"', order_quantity: 100, maximum_receivable: 80,
      received_total: 20, remaining_receivable: 60, order_maximum: 100, reported_minimum: 80, receipt_date: '2026-11-02',
      actual_color: '', unit_name: '件', reporting_basis_ready: true, reporting_operations: [] }
    request.get.mockResolvedValueOnce({ data: { data } })
    const signal = new AbortController().signal
    expect(await fetchFinishedReceiptPreview('plan', signal)).toEqual(data)
    expect(request.get).toHaveBeenCalledWith('/api/v1/assembly-finished-receipts/preview/', { params: { schedule_product_id: 'plan', include_task: true }, signal })
    const grey = { ...data, schedule_product_id: 'grey', actual_color: '深灰' }
    request.get.mockResolvedValueOnce({ data: { data: { ...data, other_products: [grey] } } })
    expect((await fetchFinishedReceiptPreview('plan')).other_products).toEqual([grey])
    for (const other_products of [[data], [grey, grey], [{ ...grey, remaining_receivable: -1 }]]) {
      request.get.mockResolvedValueOnce({ data: { data: { ...data, other_products } } })
      await expect(fetchFinishedReceiptPreview('plan')).rejects.toThrow('入库预览不完整')
    }
    request.get.mockResolvedValueOnce({ data: { data: { ...data, schedule_product_id: 'other' } } })
    await expect(fetchFinishedReceiptPreview('plan')).rejects.toThrow('入库预览不完整')
  })
  it('整单数量批量提交，返回行不全时仍按原请求核对', async () => {
    const payload = { request_id: 'request', schedule_product_id: 'a', receipt_date: '2026-11-02',
      lines: [{ schedule_product_id: 'a', received_quantity: 3 }, { schedule_product_id: 'b', received_quantity: 4 }] }
    const items = ['a', 'b'].map(id => ({ schedule_product_id: id, id, receipt_number: 'FG-' + id, status: 'PENDING' }))
    request.post.mockResolvedValueOnce({ data: { data: { items, replayed: false } } })
    expect(await createFinishedReceipt(payload, '"task"')).toEqual({ items, replayed: false })
    expect(request.post).toHaveBeenCalledWith('/api/v1/assembly-finished-receipts/batch/', payload, { headers: { 'If-Match': '"task"' }, timeout: 30000 })
    request.post.mockResolvedValueOnce({ data: { data: { items: items.slice(1), replayed: true } } })
    await expect(createFinishedReceipt(payload, '"task"')).rejects.toThrow('未收到完整入库结果')
  })
  it('库位只请求按计划授权的手机接口，不请求库存总览', async () => {
    request.get.mockResolvedValueOnce({ data: { data: { warehouses: [], zones: [], locations: [] } } })
    await fetchFinishedReceiptOptions('plan')
    expect(request.get).toHaveBeenCalledWith('/api/v1/workshop-mobile/finished-receipt-options/', { params: { schedule_product_id: 'plan' }, signal: undefined })
  })
  it('只POST创建接口并传If-Match，允许原请求已被仓库确认的真实重放结果', async () => {
    const payload = { request_id: 'request', schedule_product_id: 'plan', location_id: 'location', receipt_date: '2026-11-02', received_quantity: 10, quantity_per_box: null, actual_color: '蓝色', remark: '' }
    const result = { id: 'receipt', receipt_number: 'FG-TEST', status: 'CONFIRMED', replayed: true }
    request.post.mockResolvedValueOnce({ data: { data: result } })
    expect(await createFinishedReceipt(payload, '"one"')).toEqual(result)
    expect(request.post).toHaveBeenCalledWith('/api/v1/assembly-finished-receipts/', payload, { headers: { 'If-Match': '"one"' }, timeout: 30000 })
    request.post.mockResolvedValueOnce({ data: { data: { id: 'receipt' } } })
    await expect(createFinishedReceipt(payload, '"one"')).rejects.toThrow('未收到完整入库结果')
  })
})
