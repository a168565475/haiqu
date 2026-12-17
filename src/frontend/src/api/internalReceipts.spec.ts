import { beforeEach, describe, expect, it, vi } from 'vitest'
import { apiClient } from './request'
import { fetchDirectReceiptOptions } from './internalReceipts'
import { confirmInternalReceipt, confirmInternalReceiptBatch, confirmInternalReceiptRecord, deleteInternalReceiptRecord, fetchMetalReceiptPreview, fetchReceiptPreview, fetchSemiReceiptRecord, fetchSemiReceiptRecords, findInternalReceipt } from './internalReceipts'
import type { ReceiptPayload } from '@/types/internalReceipt'
vi.mock('./request',()=>({apiClient:{get:vi.fn(),post:vi.fn(),delete:vi.fn()}}))
describe('厂内半成品入库接口契约',()=>{
  beforeEach(()=>vi.clearAllMocks())
  it('仓库直接入库使用独立的来源、预览、单色、多色和回查接口，只接受已确认的库存回执', async () => {
    const root = '/api/v1/semi-finished-receipts/direct'
    const request = { request_id: 'r', schedule_product_id: 'a', plan_category: 'SEWING' as const, receipt_date: '2026-12-16',
      zone_id: 'zone-1', remark: '', lines: [{ bom_line_id: 'b1', quantity: '3' }] }
    const receipt = { receipt_id: 'receipt', receipt_number: 'RK1', status: 'CONFIRMED', record_ids: ['stock-1'] }
    vi.mocked(apiClient.get).mockResolvedValue({ data: { data: receipt } })
    await fetchDirectReceiptOptions({ search: 'HT001' })
    expect(apiClient.get).toHaveBeenLastCalledWith(root + '-options/', { params: { search: 'HT001' }, timeout: 15000 })
    await fetchReceiptPreview('a', 'SEWING', true)
    expect(apiClient.get).toHaveBeenLastCalledWith(root + '-preview/', { params: { schedule_product_id: 'a', plan_category: 'SEWING' }, timeout: 15000 })
    await fetchMetalReceiptPreview({ production_task_id: 'task' }, true)
    expect(apiClient.get).toHaveBeenLastCalledWith(root + '-preview/', { params: { production_task_id: 'task', plan_category: 'METAL' }, timeout: 15000 })
    vi.mocked(apiClient.post).mockResolvedValueOnce({ data: { data: { ...receipt, status: 'PENDING' } } })
      .mockResolvedValueOnce({ data: { data: receipt } })
    await expect(confirmInternalReceipt(request, '"v1"', true)).rejects.toThrow('原编号核对')
    await confirmInternalReceipt(request, '"v1"', true)
    expect(apiClient.post).toHaveBeenLastCalledWith(root + '/', request, { headers: { 'If-Match': '"v1"' }, timeout: 30000 })
    const batch = { ...request, other_products: [{ schedule_product_id: 'b', etag: '"v2"', zone_id: 'zone-2', remark: '', lines: [{ bom_line_id: 'b2', quantity: '2' }] }] }
    const items = [{ ...receipt, schedule_product_id: 'a' }, { ...receipt, schedule_product_id: 'b', receipt_number: 'RK2', record_ids: ['stock-2'] }]
    vi.mocked(apiClient.post).mockResolvedValueOnce({ data: { data: { items } } })
    expect((await confirmInternalReceipt(batch, '"v1"', true)).receipt_number).toBe('RK1、RK2')
    expect(apiClient.post).toHaveBeenLastCalledWith(root + '-batch/', batch, { headers: { 'If-Match': '"v1"' }, timeout: 30000 })
    await findInternalReceipt('r', true)
    expect(apiClient.get).toHaveBeenLastCalledWith(root + '-by-request/r/', { timeout: 15000 })
  })
  it('多色各带来源和版本，不把不完整回执当作成功，按原请求一起核对', async () => {
    const payload: ReceiptPayload = { request_id: 'request-batch', schedule_product_id: 'p1', plan_category: 'SEWING',
      receipt_date: '2026-12-15', remark: '', lines: [{ bom_line_id: 'b1', quantity: '7' }],
      other_products: [{ schedule_product_id: 'p2', etag: '"v2"', remark: '', lines: [{ bom_line_id: 'b2', quantity: '8' }] }] }
    const items = ['p1', 'p2'].map((schedule_product_id, i) => ({ schedule_product_id, receipt_id: 'r' + i,
      receipt_number: 'RK' + i, status: 'PENDING', record_ids: [], replayed: true }))
    vi.mocked(apiClient.post).mockResolvedValueOnce({ data: { data: { items: items.slice(0, 1) } } })
      .mockResolvedValueOnce({ data: { data: { items } } })
    await expect(confirmInternalReceipt(payload, '"v1"')).rejects.toThrow('原编号核对')
    expect((await confirmInternalReceipt(payload, '"v1"')).receipt_number).toBe('RK0、RK1')
    expect(apiClient.post).toHaveBeenLastCalledWith('/api/v1/semi-finished-receipts/batch/', payload, {
      headers: { 'If-Match': '"v1"' }, timeout: 30000,
    })
    const members = items.map((item, i) => ({ id: item.receipt_id, zone_id: 'zone' + i, etag: 'tag' + i }))
    await confirmInternalReceiptBatch(members)
    expect(apiClient.post).toHaveBeenLastCalledWith('/api/v1/semi-finished-receipts/confirm-batch/', { items: members },
      { headers: { 'If-Match': 'tag0' }, timeout: 30000 })
  })
  it('确认携带原请求编号和页面版本，超时不自动重发',async()=>{
    const payload:ReceiptPayload={request_id:'request-1',schedule_product_id:'plan-1',plan_category:'METAL',zone_id:'zone-1',receipt_date:'2026-09-28',remark:'',lines:[{bom_line_id:'part-1',quantity:'20'}]}
    vi.mocked(apiClient.post).mockRejectedValueOnce(new Error('timeout'))
    await expect(confirmInternalReceipt(payload,'"v1"')).rejects.toThrow('timeout')
    expect(apiClient.post).toHaveBeenCalledTimes(1)
    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/semi-finished-receipts/',payload,{headers:{'If-Match':'"v1"'},timeout:30000})
  })
  it('列表只请求分页；用户查看后才请求来源详情',async()=>{
    vi.mocked(apiClient.get).mockResolvedValue({data:{data:{items:[],total:0}}})
    await fetchSemiReceiptRecords({page:2,source:'INTERNAL'})
    expect(apiClient.get).toHaveBeenCalledTimes(1)
    await fetchSemiReceiptRecord('movement-1')
    expect(apiClient.get).toHaveBeenLastCalledWith('/api/v1/semi-finished-receipts/movement-1/',{params:{direction:'IN'},timeout:15000})
  })
  it('预览只带计划和工序，不提交采购批次或自算可入数量',async()=>{
    vi.mocked(apiClient.get).mockResolvedValueOnce({data:{data:{lines:[]}}})
    await fetchReceiptPreview('plan-1','SEWING')
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/semi-finished-receipts/preview/',{params:{schedule_product_id:'plan-1',plan_category:'SEWING'},timeout:15000})
  })
  it('新版金工预览沿同一入口且只传计划和METAL',async()=>{
    vi.mocked(apiClient.get).mockResolvedValueOnce({data:{data:{lines:[],metal_processing:{blockers:[]}}}})
    await fetchMetalReceiptPreview('plan-metal')
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/semi-finished-receipts/preview/',{params:{schedule_product_id:'plan-metal',plan_category:'METAL'},timeout:15000})
  })
  it('整单金工预览只按生产任务请求，不附加具体款色', async () => {
    vi.mocked(apiClient.get).mockResolvedValueOnce({ data: { data: { lines: [] } } })
    await fetchMetalReceiptPreview({ production_task_id: 'task-1' })
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/semi-finished-receipts/preview/', {
      params: { production_task_id: 'task-1', plan_category: 'METAL' }, timeout: 15000,
    })
  })
  it('按原request_id只读回查，不隐式POST',async()=>{
    vi.mocked(apiClient.get).mockResolvedValueOnce({data:{data:{receipt_number:'RK-real'}}})
    expect(await findInternalReceipt('request-1')).toEqual({receipt_number:'RK-real'})
    expect(apiClient.get).toHaveBeenCalledWith('/api/v1/semi-finished-receipts/by-request/request-1/',{timeout:15000})
    expect(apiClient.post).not.toHaveBeenCalled()
  })
  it('仓管确认现有待入库记录使用独立确认动作', async () => {
    vi.mocked(apiClient.post).mockResolvedValueOnce({ data: { data: { receipt_id: 'receipt-1', receipt_number: 'RK-001', status: 'CONFIRMED', replayed: false, record_ids: ['movement-1'] } } })
    await expect(confirmInternalReceiptRecord('receipt-1')).resolves.toMatchObject({ status: 'CONFIRMED' })
    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/semi-finished-receipts/receipt-1/confirm/', undefined, { headers: undefined, timeout: 30000 })
  })
  it('仓管确认裁剪入库时提交所选库区和详情版本', async () => {
    vi.mocked(apiClient.post).mockResolvedValueOnce({ data: { data: { status: 'CONFIRMED' } } })
    await confirmInternalReceiptRecord('receipt-1', '"v1"', 'zone-1')
    expect(apiClient.post).toHaveBeenCalledWith('/api/v1/semi-finished-receipts/receipt-1/confirm/',
      { zone_id: 'zone-1' }, { headers: { 'If-Match': '"v1"' }, timeout: 30000 })
  })
  it('删除待入库单携带版本并接受204空响应，不转换成确认动作', async () => {
    vi.mocked(apiClient.delete).mockResolvedValueOnce({ status: 204 })
    await expect(deleteInternalReceiptRecord('receipt-1', '"v1"')).resolves.toBeUndefined()
    expect(apiClient.delete).toHaveBeenCalledWith('/api/v1/semi-finished-receipts/receipt-1/', { headers: { 'If-Match': '"v1"' }, timeout: 30000 })
    expect(apiClient.post).not.toHaveBeenCalled()
  })
})
