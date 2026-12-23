import type { FinishedGoodsOutbound, FinishedGoodsOutboundLine as Line } from '@/types/inventory'

function groupBy(lines: Line[], key: (line: Line) => string) {
  const groups = new Map<string, Line[]>()
  for (const line of lines) {
    const id = key(line)
    if (!groups.has(id)) groups.set(id, [])
    groups.get(id)!.push(line)
  }
  return [...groups.values()]
}

function joined(lines: Line[], field: keyof Line) {
  return [...new Set(lines.map(line => line[field] || '—'))].join('、')
}

function quantities(lines: Line[], field: 'order_quantity' | 'received_quantity' | 'outbound_quantity', showUnit = false) {
  const byUnit = groupBy(lines, line => line.unit_name || '')
  return byUnit.map(group => {
    // 同款可能来自多个入库批次。订单量按产品行算一次，入库量按原入库单算一次。
    let sources = group
    if (field === 'order_quantity') sources = groupBy(group, line => line.production_task_product_id || line.id).map(rows => rows[0]!)
    if (field === 'received_quantity') sources = groupBy(group, line => line.receipt_id || line.id).map(rows => rows[0]!)
    const value = sources.some(line => line[field] == null) ? '—'
      : sources.reduce((sum, line) => sum + Number(line[field]), 0).toLocaleString('zh-CN')
    const unit = group[0]?.unit_name
    return unit && (showUnit || byUnit.length > 1) ? value + ' ' + unit : value
  }).join('、')
}

export function outboundSummary(document: FinishedGoodsOutbound) {
  if (!document.lines.length) return [null]
  // 新出货单只允许一个任务。历史跨任务单仍按实际归属分行，共用一份单号和费用。
  return groupBy(document.lines, line => line.task_number_snapshot || document.task_number_snapshot || '').map(lines => {
    const products = groupBy(lines, line => JSON.stringify([line.production_task_product_id, line.product_code_snapshot,
      line.product_name_snapshot, line.actual_color, line.material_snapshot, line.specification_snapshot, line.unit_name]))
    return {
      id: lines[0]!.id, task_number_snapshot: lines[0]!.task_number_snapshot,
      product_code_snapshot: joined(lines, 'product_code_snapshot'), product_name_snapshot: joined(lines, 'product_name_snapshot'),
      item_number_snapshot: joined(lines, 'item_number_snapshot'), specification_snapshot: joined(lines, 'specification_snapshot'),
      material_snapshot: joined(lines, 'material_snapshot'), unit_name: joined(lines, 'unit_name'),
      receipt_number: joined(lines, 'receipt_number'), warehouse_name: joined(lines, 'warehouse_name'),
      location_number: joined(lines, 'location_number'),
      order_quantity: quantities(lines, 'order_quantity'), received_quantity: quantities(lines, 'received_quantity'),
      outbound_quantity: quantities(lines, 'outbound_quantity'),
      products: products.map(parts => ({
        name: joined(parts, 'product_name_snapshot'), specification: joined(parts, 'specification_snapshot'),
        color: joined(parts, 'actual_color'), material: joined(parts, 'material_snapshot'),
        quantity: quantities(parts, 'outbound_quantity', true), voucher: joined(parts, 'receipt_number'),
      })),
    }
  })
}
