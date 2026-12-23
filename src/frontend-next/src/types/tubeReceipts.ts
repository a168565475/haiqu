import type { TubeOrderDetail } from './tubeOutsourcing'

export interface TubeReceiptPreview {
  order: TubeOrderDetail; etag: string; can_receive: boolean; blockers: string[]; actor_name: string; today: string
  warehouses: { id: string; name: string }[]
  zones: { id: string; warehouse_id: string; warehouse: string; name: string }[]
}
