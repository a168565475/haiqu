import {beforeEach, describe, expect, it, vi} from 'vitest'
import {
  fetchMobileOutsourcingDetail, fetchMobileOutsourcingOrders, fetchSewingPickupTargets,
  resetOutsourcingScopeCache, submitProcessorPickup,
} from './outsourcingMobile'
import type {MobileOutsourcingDetail} from '@/types/outsourcingMobile'

const http = vi.hoisted(() => ({get: vi.fn(), post: vi.fn()}))
vi.mock('@/utils/request', () => ({apiClient: http}))
const unified = '/api/v1/unified-outsourcing-orders/'
const tube = '/api/v1/tube-outsourcing-orders/'
const envelope = (data: unknown) => ({data: {data}, headers: {}})
const print = {id: 'print', product_line_id: 'blue'} as MobileOutsourcingDetail
const allow = () => true
const sewing = {id: 'craft', outsourcing_code: 'SEWING'}
const printing = {id: 'printing', outsourcing_code: 'SCREEN_PRINTING'}

beforeEach(() => {vi.resetAllMocks(); resetOutsourcingScopeCache()})

describe('外发读写契约', () => {
  it('旧外发单的同一批回货按加工分配对应产品颜色和实际库区', async () => {
    const product = (color: string, allocation: string) => ({
      id: 'product-' + allocation,
      product: {product_name: '空心椅', color_name: color},
      processing_items: [{id: 'part-' + color, part_name: '椅面', allocations: [
        {id: allocation, unit: '套', returned_quantity: '3.0000'},
      ]}],
    })
    http.get.mockResolvedValueOnce(envelope({
      id: 'old', craft: {name: '车缝'}, products: [product('藏青', 'blue'), product('卡其', 'khaki')],
      returns: [{id: 'receipt', return_number: 'RH-1', return_date: '2026-12-02', received_by: '收货员',
        zone_name: '正品区', defective_zone_name: '隔离区', lines: [
          {allocation_id: 'khaki', returned_quantity: '3.0000', unit: '套', quality: 'DEFECTIVE'},
          {allocation_id: 'blue', returned_quantity: '3.0000', unit: '套', quality: 'AVAILABLE'},
        ]}],
    }))
    const detail = await fetchMobileOutsourcingDetail({id: 'old', detailAccess: 'REGULAR', hasPermission: allow})
    expect(detail.legacy_products).toEqual([{id: 'product-blue', label: '空心椅 · 藏青'}, {id: 'product-khaki', label: '空心椅 · 卡其'}])
    expect(detail.lines.map(line => [line.legacy_product_id, line.id])).toEqual([['product-blue', 'blue'], ['product-khaki', 'khaki']])
    expect(detail.receipt_records).toHaveLength(1)
    expect(detail.receipt_records![0]).toMatchObject({receipt_number: 'RH-1', receipt_date: '2026-12-02', actor_name: '收货员',
      lines: [
        {part_name: '空心椅 · 卡其 · 椅面', order_line_id: 'khaki', received_quantity: '3.0000', unit: '套', zone_name: '隔离区'},
        {part_name: '空心椅 · 藏青 · 椅面', order_line_id: 'blue', received_quantity: '3.0000', unit: '套', zone_name: '正品区'},
      ]})
  })

  it('旧单回货明细不能定位某个加工分配时，只提供整单记录', async () => {
    http.get.mockResolvedValueOnce(envelope({id: 'old', craft: {name: '车缝'},
      products: ['blue', 'green'].map(id => ({id, product: {product_name: '椅子', color_code: id}, processing_items: []})),
      returns: [{lines: [{allocation_id: 'missing', returned_quantity: '1.0000', unit: '片'}]}],
    }))
    const detail = await fetchMobileOutsourcingDetail({id: 'old', detailAccess: 'REGULAR', hasPermission: allow})
    expect(detail.legacy_products).toBeUndefined()
    expect(detail.receipt_records![0].lines[0].received_quantity).toBe('1.0000')
  })

  it('查看与仓库办理按不同工艺范围读取，专权丝印走单据授权详情接口', async () => {
    http.get.mockResolvedValueOnce(envelope({crafts: [printing], factories: []}))
      .mockResolvedValueOnce(envelope({crafts: [sewing], factories: []}))
      .mockResolvedValueOnce({data: {data: [], meta: {page: 1, total: 0, total_pages: 0}}})
      .mockResolvedValueOnce(envelope({id: 'print'}))
    const rows = await fetchMobileOutsourcingOrders({craftCode: 'SEWING', hasPermission: allow, generation: 1, page: 1})
    expect(rows.options.warehouseMode).toBe(true)
    expect(http.get).toHaveBeenNthCalledWith(3, unified, expect.objectContaining({params: expect.objectContaining({craft_id: 'craft', warehouse_stage: 'all'})}))
    await fetchMobileOutsourcingDetail({id: 'print', detailAccess: 'CUT_PIECE_PRINTING', hasPermission: allow})
    expect(http.get).toHaveBeenLastCalledWith('/api/v1/cut-piece-printing-orders/print/', expect.anything())
  })

  it('精确匹配合单内颜色，按车缝部位去向分厂并取两边可用量的较小值', async () => {
    const row = {record_type: 'TUBE', is_plan: true, id: 'red-plan', sewing_products: [
      {id: 'red-plan', product_line_id: 'red'}, {id: 'blue-plan', product_line_id: 'blue'},
    ]}
    const source = (key: string, order = 'print') => ({
      component_identity: key, part_name: key, unit: '片', max_quantity: '100', blockers: [],
      processor_source: {order_id: order, order_line_id: key + '-line'},
    })
    const inputs = ['a', 'b', 'c', 'd'].map(key => ({component_identity: key, factory_id: key, factory_name: key + '厂',
      target_quantity: key === 'b' ? '200' : '90', dispatched_quantity: key === 'd' ? '90' : '40'}))
    http.get.mockResolvedValueOnce(envelope({crafts: [printing], factories: []}))
      .mockResolvedValueOnce(envelope({crafts: [sewing], factories: []}))
      .mockResolvedValueOnce({data: {data: [{record_type: 'ORIGINAL'}], meta: {total_pages: 2}}})
      .mockResolvedValueOnce({data: {data: [row], meta: {total_pages: 2}}})
      .mockResolvedValueOnce(envelope({id: 'blue-plan', craft_id: 'craft', product_line_id: 'blue', schedule_product_id: 'schedule',
        order_number: '外发01', etag: '"v2"', sewing_group_id: 'red-plan', permissions: {can_dispatch: true},
        plan_options: {source_kinds: [{value: 'PROCESSOR'}]}, inputs}))
      .mockResolvedValueOnce(envelope({inputs: [source('a'), source('b'), source('c', 'other-print'), source('d')]}))
    const targets = await fetchSewingPickupTargets({printOrder: print, hasPermission: allow, generation: 1})
    expect(targets.map(item => [item.factoryId, item.pieces.map(piece => piece.max_quantity)])).toEqual([['a', ['50']], ['b', ['100']]])
    expect(http.get).toHaveBeenNthCalledWith(5, tube + 'blue-plan/', {params: {warehouse_stage: 'all'}, signal: undefined})
    expect(http.get).toHaveBeenLastCalledWith(tube + 'source-context/', {
      params: {plan_id: 'blue-plan', schedule_product_id: 'schedule', craft_id: 'craft', source_kind: 'PROCESSOR'}, signal: undefined,
    })
    const input = {clientRequestId: 'same-attempt', actualDispatchDate: '2026-12-04', remark: '',
      target: targets[0], lines: [{component_identity: 'a', print_order_line_id: 'a-line', quantity: '50'}]}
    http.post.mockResolvedValue(envelope({id: 'blue-plan'}))
    await submitProcessorPickup(input)
    expect(http.post).toHaveBeenLastCalledWith(tube + 'blue-plan/plan-dispatch/', {
      client_request_id: input.clientRequestId, actual_dispatch_date: input.actualDispatchDate, remark: '', materials: [],
      products: [{plan_id: 'blue-plan', batches: [{source_kind: 'PROCESSOR', zone_id: null, inputs: input.lines}]}],
    }, {timeout: 30000, headers: {'If-Match': '"v2"'}})
    await submitProcessorPickup({...input, target: {...input.target, sewingGroupId: null}})
    expect(http.post).toHaveBeenLastCalledWith(tube + 'blue-plan/plan-dispatch/', {
      client_request_id: input.clientRequestId, actual_dispatch_date: input.actualDispatchDate, remark: '',
      source_kind: 'PROCESSOR', zone_id: null, inputs: input.lines,
    }, expect.anything())
  })

  it('接收单数据范围未授权时不调用裁片来源接口', async () => {
    http.get.mockResolvedValueOnce(envelope({crafts: [], factories: []}))
      .mockResolvedValueOnce(envelope({crafts: [sewing], factories: []}))
      .mockResolvedValueOnce({data: {data: [{record_type: 'TUBE', is_plan: true, id: 'plan'}], meta: {total_pages: 1}}})
      .mockResolvedValueOnce(envelope({product_line_id: 'blue', schedule_product_id: 'sp', permissions: {can_dispatch: false}}))
    expect(await fetchSewingPickupTargets({printOrder: print, hasPermission: allow, generation: 1})).toEqual([])
    expect(http.get).toHaveBeenCalledTimes(4)
  })
})
