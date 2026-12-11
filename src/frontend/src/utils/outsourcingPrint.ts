import { groupPowderLines } from "./powderGroups"
import type { OutsourcingOrderDetail } from '@/types/outsourcing'
import type { OutsourcingPrintDocumentData, OutsourcingPrintKind } from '@/types/outsourcingPrint'
import type { TubeOrderDetail } from '@/types/tubeOutsourcing'

export const SPRAY_PLAN_TITLE = '嗨趣休闲用品有限公司喷塑计划'

export function isTubeSprayOrder(order: Pick<TubeOrderDetail, 'source_kind' | 'category'>): boolean {
  return order.category !== 'cutting' && ['RAW_PIPE', 'PUBLIC_SEMI', 'METAL'].includes(order.source_kind)
}

function value(value: string | number | null | undefined): string {
  return value == null || String(value).trim() === '' ? '—' : String(value).trim()
}

function dateTime(input: string | undefined): string {
  if (!input) return '—'
  const date = new Date(input)
  if (Number.isNaN(date.getTime())) return '—'
  return new Intl.DateTimeFormat('sv-SE', {
    timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', second: '2-digit', hourCycle: 'h23',
  }).format(date)
}

export function buildRegularPrintDocument(detail: OutsourcingOrderDetail): OutsourcingPrintDocumentData {
  const createdAt = dateTime(detail.created_at)
  return {
    kind: 'processing', title: '委外加工单', orderNumber: value(detail.order_number),
    submittedBy: value(detail.created_by?.name), submittedAt: createdAt, updatedAt: dateTime(detail.updated_at),
    craftName: value(detail.craft.name), factoryNames: value(detail.factory_names.join('、')),
    preparedBy: value(detail.created_by?.name), preparedDate: createdAt.slice(0, 10), deliveryDate: value(detail.delivery_date),
    productName: value([...new Set(detail.products.map(row => row.product.product_name).filter(Boolean))].join('、')),
    dispatchDate: '—', remark: detail.remark || '',
    plans: detail.products.map(product => ({
      id: product.id, completed: detail.status === 'COMPLETED' ? '是' : '否', orderNumber: value(detail.sales_order_number),
      itemNumber: value(product.product.item_number || product.product.product_number), productName: value(product.product.product_name),
      plannedQuantity: value(product.planned_quantity), color: value(product.product.color_name), specification: value(product.product.specification),
    })),
    materials: detail.products.flatMap(product => product.processing_items.flatMap(item => item.allocations.flatMap(allocation =>
      allocation.materials.map(material => ({
        id: material.id, orderNumber: value(detail.sales_order_number), name: value(material.name),
        unitConsumption: value(material.unit_consumption), orderQuantity: value(product.order_quantity),
        issueQuantity: value(material.planned_issue_quantity), unit: value(material.unit),
        specification: value(material.specification), color: value(material.color), material: value(material.material),
      })),
    ))),
    sprayRows: [],
  }
}

export function buildTubePrintDocument(detail: TubeOrderDetail, kind: OutsourcingPrintKind): OutsourcingPrintDocumentData {
  const createdAt = dateTime(detail.created_at)
  const orderNumber = value(detail.task_order_number)
  const materials = detail.materials || []
  const factoryNames = [...new Set([...detail.lines, ...materials].map(row => row.factory_name).filter(Boolean))]
  const isCutting = detail.category === 'cutting' || ['PUBLIC_CUTTING', 'SEWING'].includes(detail.source_kind)
  const outputUnit = detail.output_unit || (isCutting ? '套' : '支')
  const separateDueDate = (date?: string) => date !== detail.expected_return_date ? date : undefined
  return {
    kind, title: kind === 'spray' ? `${orderNumber}单 ${SPRAY_PLAN_TITLE}` : '委外加工单',
    orderNumber: value(detail.order_number), submittedBy: value(detail.created_by_name), submittedAt: createdAt,
    updatedAt: dateTime(detail.updated_at), craftName: value(detail.craft_name), factoryNames: value(factoryNames.join('、')),
    preparedBy: value(detail.created_by_name), preparedDate: createdAt.slice(0, 10), deliveryDate: value(detail.expected_return_date),
    productName: value(detail.product_name), dispatchDate: value(detail.actual_dispatch_date || detail.planned_dispatch_date), remark: detail.remark || '',
    plans: [{
      id: detail.schedule_product_id || detail.product_line_id, completed: detail.status === 'COMPLETED' ? '是' : '否', orderNumber,
      itemNumber: value(detail.item_number || detail.product_number), productName: value(detail.product_name),
      plannedQuantity: value(detail.planned_quantity), color: value(detail.color), specification: value(detail.specification),
    }],
    materials: [
      ...detail.lines.map(line => ({
        id: line.id, orderNumber, name: value(line.part_name), expectedReturnDate: separateDueDate(line.expected_return_date), unitConsumption: value(line.pieces_per_product),
        orderQuantity: value(detail.quantity), issueQuantity: value(line.quantity), unit: detail.part_flow ? value(line.unit) : outputUnit,
        specification: value(line.specification) + (!isCutting && value(line.cutting_length_mm) !== '—' ? ` × ${value(line.cutting_length_mm)}mm` : ''),
        color: value(line.raw_color), material: value(line.material),
      })),
      ...materials.map(material => ({
        id: material.id, orderNumber, name: value(material.name), unitConsumption: value(material.unit_consumption),
        orderQuantity: value(detail.quantity), issueQuantity: value(material.quantity), unit: value(material.unit),
        specification: value(material.specification), color: value(material.color), material: value(material.material),
      })),
    ],
    sprayRows: detail.lines.map(line => ({
      id: line.id, factoryName: value(line.factory_name), partName: value(line.part_name), expectedReturnDate: separateDueDate(line.expected_return_date),
      specification: value(line.tube_diameter || line.specification), cuttingLength: value(line.cutting_length_mm),
      unitConsumption: value(line.pieces_per_product), orderQuantity: value(detail.quantity), totalQuantity: value(line.quantity), sprayColor: value(line.spray_color),
    })),
  }
}


export function buildSewingGroupPrintDocument(representative: TubeOrderDetail, members: TubeOrderDetail[], kind: OutsourcingPrintKind = 'processing'): OutsourcingPrintDocumentData {
  const document = buildTubePrintDocument(representative, kind)
  const colors = new Map(representative.sewing_products?.map(row => [row.id, row.product_color_display]))
  const memberDocuments = members.map(order => {
    const color = colors.get(order.id) || order.color
    const productLabel = [order.product_name, color].filter(Boolean).join(' · ')
    const part = buildTubePrintDocument({ ...order, color }, kind)
    part.materials = part.materials.map(row => ({ ...row, name: productLabel + ' · ' + row.name }))
    part.sprayRows = part.sprayRows.map(row => ({ ...row, partName: productLabel + ' · ' + row.partName }))
    return part
  })
  let materials = memberDocuments.flatMap(item => item.materials)
  let sprayRows = memberDocuments.flatMap(item => item.sprayRows)
  if (members.some(m => m.lines.some(l => l.powder_stock_key)) && ['METAL','PUBLIC_SEMI','RAW_PIPE'].includes(representative.source_kind)) {
    const lines = members.flatMap((member, i) => member.lines.map((line, j) => ({ member, line,
      spray: memberDocuments[i]!.sprayRows[j]!, material: memberDocuments[i]!.materials[j]! })))
    const grouped = groupPowderLines(lines, row => row.line)
    materials = []; sprayRows = []
    for (const group of grouped) {
      const { line, spray, material } = group[0]!
      if (!line.powder_stock_key) { materials.push(material); sprayRows.push(spray); continue }
      const orders = new Map(group.map(r => [r.member.id, Number(r.member.quantity)]))
      const orderQuantity = String([...orders.values()].reduce((n, v) => n + v, 0))
      const total = String(group.reduce((n, r) => n + Number(r.line.quantity), 0))
      const unitConsumption = group.every(r => Number(r.line.pieces_per_product) === Number(line.pieces_per_product))
        && orders.size === group.length ? spray.unitConsumption : '—'
      const dimensions = [line.powder_specification || line.tube_diameter || line.specification, line.thickness && '壁厚 ' + line.thickness + ' mm'].filter(Boolean).join(' / ')
      materials.push({ ...material, name: line.part_name, orderQuantity, unitConsumption, issueQuantity: total,
        specification: dimensions + ' / 长 ' + line.cutting_length_mm + ' mm', color: line.spray_color })
      sprayRows.push({ ...spray, partName: line.part_name, orderQuantity, unitConsumption, totalQuantity: total, specification: dimensions })
    }
    members.forEach((m, i) => materials.push(...memberDocuments[i]!.materials.slice(m.lines.length)))
  }
  return { ...document, productionTaskNumber: representative.task_number, plans: memberDocuments.flatMap(item => item.plans), materials, sprayRows, productName: value([...new Set(members.map(m => m.product_name))].join('、')),
    factoryNames: value([...new Set(members.flatMap(item => item.lines.map(line => line.factory_name)).filter(Boolean))].join('、')) }
}
