import type { TubeOrderDetail, TubeSourceKind, TubeSourceRow } from '@/types/tubeOutsourcing'
import type { SewingPlanMember } from '@/types/sewingPlanOperations'
import type { TubeReceiptPreview } from '@/types/tubeReceipts'
import type { ProcessingMaterialPair } from '@/types/processingMaterial'

export function tubeMaterialColumn(row: ProcessingMaterialPair & { thickness?: string; spray_color?: string }, key: 'shape' | 'thickness' | 'spray_color'): string {
  const output = row.output_material_selection_snapshot
  const input = row.input_material_selection_snapshot
  const value = key === 'spray_color'
    ? (output?.processing_stage === 'POWDER_COATING' ? output.attributes?.color : undefined) || row.spray_color
    : output?.attributes?.[key] || input?.attributes?.[key] || (key === 'thickness' ? row.thickness : undefined)
  return value == null || value === '' ? '—' : String(value)
}

const stateLabels: Record<string, string> = { PENDING_DISPATCH: '待外发', PROCESSING: '加工中', CANCELLED: '已取消', COMPLETED: '已结束' }
export function tubeOrderStatusLabel(status: string, isPlan?: boolean, printing?: boolean) {
  if (printing && isPlan && status === 'COMPLETED') return '交付达标'
  return isPlan && status === 'COMPLETED' ? '入库达标' : stateLabels[status] || '—'
}

export function noPrintingPiecesToReceive(order: TubeOrderDetail) {
  return order.screen_print_pieces === true && !order.lines.some(line => Number(line.receivable_quantity) > 0)
}

export function sewingMemberLabel(product: SewingPlanMember) {
  return `${product.product_name} · ${product.product_color_display || '颜色未填'}`
}

export const tubeSourceLabels: Record<TubeSourceKind, string> = {
  RAW_PIPE: '原材料', PUBLIC_SEMI: '未喷塑半成品', METAL: '未入库半成品',
  PUBLIC_CUTTING: '已入库裁片半成品', SEWING: '车缝完成未入库直发',
  CUTTING: '车间裁片直发', PUBLIC_PIECE: '裁片库存', PUBLIC_PART: '车缝部位库存', PROCESSOR: '加工点发出',
}
export const isCuttingSource = (source: string | undefined) => ['PUBLIC_CUTTING', 'SEWING', 'CUTTING', 'PUBLIC_PIECE', 'PUBLIC_PART', 'PROCESSOR'].includes(source || '')
export const isDirectSource = (source: string | undefined) => ['METAL', 'SEWING', 'CUTTING', 'PROCESSOR'].includes(source || '')

export function defaultOutsourcingReceiptWarehouse(source: TubeSourceKind, warehouses: TubeReceiptPreview['warehouses']) {
  const warehouseName = isCuttingSource(source) ? '成品布面仓' : '管材喷塑仓'
  return warehouses.find(warehouse => warehouse.name === warehouseName)?.id
}

export function wholeTubeQuantity(value: string): number | null {
  const text = value.trim()
  if (!/^\d+$/.test(text)) return null
  const result = Number(text)
  return Number.isSafeInteger(result) ? result : null
}

export function tubeRoots(quantity: string, piecesPerBar: string | null): number | null {
  if (!quantity.trim()) return 0
  const pieces = wholeTubeQuantity(quantity)
  if (pieces === 0) return 0
  const perBar = wholeTubeQuantity(piecesPerBar || '')
  if (pieces === null || !perBar || pieces % perBar !== 0) return null
  return pieces / perBar
}

export function tubeMeters(quantity: string, row: Pick<TubeSourceRow, 'pieces_per_bar' | 'raw_bar_length_m'>): string | null {
  const roots = tubeRoots(quantity, row.pieces_per_bar)
  if (roots === 0) return '0.00'
  const length = row.raw_bar_length_m || ''
  if (roots === null || !/^\d+(?:\.\d{1,2})?$/.test(length)) return null
  const [whole = '0', fraction = ''] = length.split('.')
  const cents = (BigInt(whole) * 100n + BigInt(fraction.padEnd(2, '0'))) * BigInt(roots)
  return `${cents / 100n}.${String(cents % 100n).padStart(2, '0')}`
}

export function tubeQuantityError(quantity: string, row: TubeSourceRow, raw: boolean, unit = '支'): string {
  if (!quantity.trim()) return ''
  const pieces = wholeTubeQuantity(quantity)
  if (pieces === null) return `${row.part_name}：请填写整数${unit}数，不支持负数、小数或文字。`
  if (!pieces) return ''
  if (row.blockers.length) return `${row.part_name}：${row.blockers.join('；')}`
  if (raw && (tubeRoots(quantity, row.pieces_per_bar) === null || tubeMeters(quantity, row) === null)) {
    return `${row.part_name}：每根切${row.pieces_per_bar || '—'}支，填写支数须能整除为根，请填写每根切割支数的整数倍。`
  }
  const maximum = wholeTubeQuantity(row.max_quantity)
  if (maximum === null || pieces > maximum) return `${row.part_name}：本次最多可发${row.max_quantity}${unit}，不能超量。`
  return ''
}
