import { computed, reactive, ref } from 'vue'
import type { ReceiptColorEntry, ReceiptPreview, ReceiptPreviewLine } from '@/types/internalReceipt'
import { receiptSetFields } from './useReceiptSets'

export const receiptLineUnit = (line: ReceiptPreviewLine) => line.unit || line.attributes.unit_name
export type ReceiptInputLine = ReceiptPreviewLine & { productId: string; rowKey: string; quantity: string }

export function receiptQuantityError(line: ReceiptInputLine) {
  const value = Number(line.quantity || 0)
  if (!Number.isSafeInteger(value) || value < 0) return '请填写非负整数'
  return value > Number(line.can_receive)
    ? `最多 ${Number(line.can_receive).toLocaleString('zh-CN')} ${receiptLineUnit(line)}` : ''
}

// 套数、手填实数及选择范围都属于排产产品。即使两个产品共用 BOM，也不共用同一输入框。
export function receiptColorDraft(preview: ReceiptPreview, direct: boolean, saved: ReceiptColorEntry | undefined, pending: () => boolean) {
  const id = preview.schedule_product_id
  const submitted = new Map(saved?.lines.map(line => [line.bom_line_id, line.quantity]))
  const rows = reactive(preview.lines.map(line => ({
    ...line, productId: id, rowKey: id + ':' + line.bom_line_id, quantity: submitted.get(line.bom_line_id) || '',
  })))
  const pieces = preview.plan_category === 'CUTTING' ? rows.filter(row => Number(row.can_receive) > 0) : []
  const pieceIds = ref(new Set(submitted.keys()))
  const lines = computed(() => {
    if (saved && pending()) return rows.filter(row => submitted.has(row.bom_line_id))
    if (!pieces.length) return rows
    return pieces.filter(row => pieceIds.value.has(row.bom_line_id))
  })
  const sets = receiptSetFields(lines, row => Number(row.can_receive) > 0, row => row.quantity,
    (row, value) => { row.quantity = value })
  const remark = ref(saved?.remark || '')
  const zoneId = ref(saved?.zone_id || '')
  const entry = computed<ReceiptColorEntry>(() => ({
    schedule_product_id: id, etag: preview.etag, remark: remark.value, ...(direct ? { zone_id: zoneId.value } : {}),
    lines: lines.value.filter(row => Number(row.quantity) > 0).map(row => ({
      bom_line_id: row.bom_line_id, quantity: String(row.quantity),
    })),
  }))
  const invalid = computed(() => !!sets.setError.value || lines.value.some(receiptQuantityError)
    || (direct && entry.value.lines.length > 0 && !preview.zones.some(zone => zone.id === zoneId.value)))
  function selectPieces(ids: Set<string>) {
    const before = pieceIds.value
    pieceIds.value = new Set(pieces.filter(row => ids.has(row.rowKey)).map(row => row.bom_line_id))
    for (const row of pieces) if (!pieceIds.value.has(row.bom_line_id)) row.quantity = ''
    if (!sets.canFillSets.value) sets.setCount.value = ''
    else sets.fillAddedRows(before)
  }
  function reset() {
    sets.setCount.value = ''
    for (const row of rows) row.quantity = ''
  }
  return reactive({ id, preview, remark, zoneId, pieces, pieceIds, lines, entry, invalid, ...sets, selectPieces, reset })
}
export type ReceiptDraft = ReturnType<typeof receiptColorDraft>

// 同款裁片只勾一次，保留每色实际行。单个产品内同名同规格的多行按出现次序区分。
export function receiptPieceChoices(drafts: ReceiptDraft[]) {
  const choices = new Map<string, ReceiptInputLine[]>()
  for (const draft of drafts) {
    const occurrences = new Map<string, number>()
    for (const row of draft.pieces) {
      const { part_name, material, specification } = row.attributes
      const identity = JSON.stringify([row.parent_part_name || '', part_name, material,
        specification === '未知' ? '' : specification || '', receiptLineUnit(row), row.stage])
      const index = occurrences.get(identity) || 0
      occurrences.set(identity, index + 1)
      const key = identity + ':' + index
      const group = choices.get(key)
      if (group) group.push(row)
      else choices.set(key, [row])
    }
  }
  return choices
}
