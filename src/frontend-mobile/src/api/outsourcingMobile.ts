import { apiClient } from '@/utils/request'
import type { PaginatedResult } from '@/kit/useMobileList'
import type { PermissionChecker } from '@/registry/modules'
import type {
  LegacyOutsourcingDetail,
  MobileOutsourcingDetail,
  MobileOutsourcingRow,
  OutsourcingCraftOption,
  OutsourcingFactoryOption,
  ProcessorPickupSubmitInput,
  ProcessorSourcePiece,
  SewingPickupTarget,
} from '@/types/outsourcingMobile'

interface DataEnvelope<T> {
  data: T
}

type ScopeOptions = { crafts: OutsourcingCraftOption[]; factories: OutsourcingFactoryOption[] }

export interface OutsourcingScopeResult {
  crafts: OutsourcingCraftOption[]
  regular: ScopeOptions
  warehouse: ScopeOptions
}

let cachedGeneration = -1
let cachedScopePromise: Promise<OutsourcingScopeResult> | null = null

export function resetOutsourcingScopeCache() {
  cachedGeneration = -1
  cachedScopePromise = null
}

async function fetchOptions(enabled: boolean, warehouse: boolean): Promise<ScopeOptions> {
  if (!enabled) return { crafts: [], factories: [] }
  const {data} = await apiClient.get<DataEnvelope<ScopeOptions>>('/api/v1/unified-outsourcing-orders/options/', {
    params: warehouse ? { warehouse_stage: 'all' } : undefined,
  })
  return data.data
}

export function fetchOutsourcingCraftScope(hasPermission: PermissionChecker, generation: number) {
  if (generation === cachedGeneration && cachedScopePromise) return cachedScopePromise
  const regular = hasPermission('outsourcing.view_outsourcingorder') || hasPermission('outsourcing.manage_cutpieceprinting')
  const warehouse = hasPermission('outsourcing.confirm_dispatch_outsourcingorder') || hasPermission('outsourcing.confirm_return_outsourcingorder')
  const request = Promise.all([fetchOptions(regular, false), fetchOptions(warehouse, true)])
    .then(([regular, warehouse]) => ({
      crafts: [...new Map([...regular.crafts, ...warehouse.crafts].map(craft => [craft.id, craft])).values()],
      regular, warehouse,
    })).catch(error => {
      if (cachedScopePromise === request) cachedScopePromise = null
      throw error
    })
  cachedGeneration = generation
  cachedScopePromise = request
  return request
}

export async function fetchMobileOutsourcingOrders(params: {
  craftCode: 'SEWING' | 'SCREEN_PRINTING'
  hasPermission: PermissionChecker
  generation: number
  page: number
  pageSize?: number
  search?: string
  status?: string
  factoryId?: string
  warehouse?: boolean
  signal?: AbortSignal
}) {
  const scope = await fetchOutsourcingCraftScope(params.hasPermission, params.generation)
  const regular = scope.regular.crafts.find(item => item.outsourcing_code === params.craftCode)
  const warehouse = scope.warehouse.crafts.find(item => item.outsourcing_code === params.craftCode)
  const warehouseMode = Boolean(warehouse && (!regular || params.warehouse))
  const craft = warehouseMode ? warehouse : regular
  const factories = (warehouseMode ? scope.warehouse : scope.regular).factories.filter(
    factory => factory.crafts?.some(item => item.id === craft?.id),
  )
  const options = { factories, dualAccess: Boolean(regular && warehouse), warehouseMode }
  if (!craft) return { data: [], meta: { page: 1, total: 0, total_pages: 0 }, options }
  const { data } = await apiClient.get<PaginatedResult<MobileOutsourcingRow>>('/api/v1/unified-outsourcing-orders/', {
    params: {
      page: params.page, page_size: params.pageSize ?? 12, craft_id: craft.id,
      search: params.search || undefined, status: params.status || undefined, factory_id: params.factoryId || undefined,
      ...(warehouseMode ? { warehouse_stage: 'all' } : {}),
    },
    signal: params.signal,
  })
  return { ...data, data: data.data.map(row => ({...row, warehouseMode})), options }
}

export async function fetchMobileOutsourcingDetail(params: {
  id: string
  detailAccess?: string
  warehouse?: boolean
  hasPermission: PermissionChecker
  signal?: AbortSignal
}): Promise<MobileOutsourcingDetail> {
  const warehouseMode = params.warehouse ?? (!params.hasPermission('outsourcing.view_outsourcingorder') && !params.hasPermission('outsourcing.manage_cutpieceprinting'))
  if (params.detailAccess === 'REGULAR') {
    const {data, headers} = await apiClient.get<DataEnvelope<LegacyOutsourcingDetail>>(`/api/v1/outsourcing-orders/${encodeURIComponent(params.id)}/`, {
      params: warehouseMode ? {warehouse_stage: 'all'} : undefined, signal: params.signal,
    })
    const order = data.data
    function productLabel({product}: LegacyOutsourcingDetail['products'][number]) {
      const name = product.color_name || ''
      const code = product.color_code || ''
      const color = name && code && !name.toUpperCase().includes(code.toUpperCase()) ? `${name}（${code}）` : name || code
      return [product.product_name || product.product_number, color].filter(Boolean).join(' · ')
    }
    const lines = order.products.flatMap(product => product.processing_items.flatMap(item => item.allocations.map(row => ({
      id: row.id, legacy_product_id: product.id, component_identity: item.id, part_name: [productLabel(product), item.part_name].filter(Boolean).join(' · '),
      factory_id: row.factory_id, factory_name: row.factory_name, unit: row.unit, quantity: row.allocated_quantity,
      ...(row.returned_quantity !== null ? {received_quantity: row.returned_quantity} : {}),
    }))))
    const allocations = new Map(lines.map(line => [line.id, line]))
    const products = order.products.map(product => ({id: product.id, label: productLabel(product)}))
    // 一笔历史回货找不到原加工分配时，只看整单，避免分色后漏掉该笔数量。
    const canFilterProducts = products.length > 1 && products.every(product => product.id && product.label)
      && order.returns.every(batch => batch.lines.every(line => allocations.has(line.allocation_id)))
    return {
      id: order.id, order_number: order.order_number, task_number: order.production_task_number, status: order.status,
      etag: String(headers?.etag || ''), is_plan: false, craft_name: order.craft.name, expected_return_date: order.delivery_date,
      planned_dispatch_date: '', product_name: products.map(product => product.label).join('、'), remark: order.remark,
      legacy_products: canFilterProducts ? products : undefined,
      schedule_product_id: null, product_line_id: '', product_number: '', color: '', quantity: '', unit: '',
      lines,
      receipt_records: order.returns.map(batch => ({
        id: batch.id, receipt_number: batch.return_number, receipt_date: batch.return_date, actor_name: batch.received_by,
        lines: batch.lines.map(line => {
          const allocation = allocations.get(line.allocation_id)
          return {
            order_line_id: line.allocation_id, component_identity: allocation?.component_identity,
            part_name: allocation?.part_name || [line.color, line.component].filter(Boolean).join(' · '),
            received_quantity: line.returned_quantity, unit: line.unit, quality_display: line.quality_display,
            zone_name: line.quality === 'DEFECTIVE' ? batch.defective_zone_name : batch.zone_name,
          }
        }),
      })),
    }
  }
  const usePrintingEndpoint = params.detailAccess === 'CUT_PIECE_PRINTING'
  const endpoint = usePrintingEndpoint
    ? `/api/v1/cut-piece-printing-orders/${encodeURIComponent(params.id)}/`
    : `/api/v1/tube-outsourcing-orders/${encodeURIComponent(params.id)}/`

  const response = await apiClient.get<DataEnvelope<MobileOutsourcingDetail>>(endpoint, {
    params: !usePrintingEndpoint && warehouseMode ? { warehouse_stage: 'all' } : undefined,
    signal: params.signal,
  })
  const detail = response.data.data
  const headerEtag = typeof response.headers?.etag === 'string' ? response.headers.etag : ''
  return { ...detail, etag: detail.etag || headerEtag }
}

export async function fetchSewingPickupTargets(params: {
  printOrder: MobileOutsourcingDetail
  hasPermission: PermissionChecker
  generation: number
  signal?: AbortSignal
}): Promise<SewingPickupTarget[]> {
  const scope = await fetchOutsourcingCraftScope(params.hasPermission, params.generation)
  const sewingCraft = scope.warehouse.crafts.find(item => item.outsourcing_code === 'SEWING')
  if (!sewingCraft) return []
  const candidateIds = new Set<string>()
  let page = 1
  for (;;) {
    const { data } = await apiClient.get<PaginatedResult<MobileOutsourcingRow>>('/api/v1/unified-outsourcing-orders/', {
      params: { page, page_size: 50, craft_id: sewingCraft.id, product_line_id: params.printOrder.product_line_id, warehouse_stage: 'all' },
      signal: params.signal,
    })
    for (const row of data.data) {
      if (!row.is_plan || row.record_type !== 'TUBE') continue
      if (row.sewing_products?.length) {
        for (const member of row.sewing_products) {
          if (member.product_line_id === params.printOrder.product_line_id) candidateIds.add(member.id)
        }
      } else candidateIds.add(row.id)
    }
    if (page >= data.meta.total_pages || !data.data.length) break
    page++
  }
  const targets: SewingPickupTarget[] = []
  for (const planId of candidateIds) {
    const plan = await fetchMobileOutsourcingDetail({ id: planId, warehouse: true, hasPermission: params.hasPermission, signal: params.signal })
    if (plan.product_line_id !== params.printOrder.product_line_id || !plan.schedule_product_id || !plan.permissions?.can_dispatch
        || !plan.plan_options?.source_kinds.some(option => option.value === 'PROCESSOR')) continue
    const { data } = await apiClient.get<DataEnvelope<{ inputs: ProcessorSourcePiece[] }>>('/api/v1/tube-outsourcing-orders/source-context/', {
      params: { plan_id: plan.id, schedule_product_id: plan.schedule_product_id, craft_id: plan.craft_id, source_kind: 'PROCESSOR' },
      signal: params.signal,
    })
    const savedInputs = new Map(plan.inputs?.map(input => [input.component_identity, input]))
    const byFactory = new Map<string, SewingPickupTarget>()
    for (const piece of data.data.inputs) {
      const input = savedInputs.get(piece.component_identity)
      if (!input || piece.processor_source?.order_id !== params.printOrder.id || piece.blockers.length) continue
      const ceiling = Math.min(Number(piece.max_quantity), Number(input.target_quantity) - Number(input.dispatched_quantity))
      if (ceiling <= 0) continue
      let target = byFactory.get(input.factory_id)
      if (!target) {
        target = { planId: plan.id, factoryId: input.factory_id, orderNumber: plan.order_number, etag: plan.etag,
          sewingGroupId: plan.sewing_group_id ?? null, factoryNames: [input.factory_name], pieces: [],
          craftId: sewingCraft.id, scheduleProductId: plan.schedule_product_id }
        byFactory.set(input.factory_id, target)
      }
      target.pieces.push({ ...piece, max_quantity: String(ceiling) })
    }
    targets.push(...byFactory.values())
  }
  return targets
}

export async function submitProcessorPickup(input: ProcessorPickupSubmitInput): Promise<MobileOutsourcingDetail> {
  const { target, clientRequestId, actualDispatchDate, remark, lines } = input
  const endpoint = `/api/v1/tube-outsourcing-orders/${encodeURIComponent(target.planId)}/plan-dispatch/`

  // 同时兼容单产品车缝总单与多颜色合并车缝总单（sewing_group）
  const body = target.sewingGroupId
    ? {
        client_request_id: clientRequestId,
        actual_dispatch_date: actualDispatchDate,
        remark,
        products: [
          {
            plan_id: target.planId,
            batches: [
              {
                source_kind: 'PROCESSOR',
                zone_id: null,
                inputs: lines,
              },
            ],
          },
        ],
        materials: [],
      }
    : {
        client_request_id: clientRequestId,
        actual_dispatch_date: actualDispatchDate,
        remark,
        source_kind: 'PROCESSOR',
        zone_id: null,
        inputs: lines,
      }

  const response = await apiClient.post<DataEnvelope<MobileOutsourcingDetail>>(endpoint, body, {
    timeout: 30000,
    headers: { 'If-Match': target.etag },
  })
  return response.data.data
}
