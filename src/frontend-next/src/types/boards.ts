/** 看板接口的数据。各块按来源权限分别给出，state 为 FORBIDDEN 时 data 为 null */
export interface BoardSection<T> {
  state: 'READY' | 'EMPTY' | 'FORBIDDEN';
  reason: string;
  data: T | null;
}

export type BoardStageState = 'DONE' | 'WORKING' | 'WAITING' | 'UNKNOWN';

export interface BoardStage {
  key: string;
  label: string;
  state: BoardStageState;
  /** 算不出或无权查看时为空，不能当成 0% */
  percent: number | null;
  note: string;
  due_date: string | null;
  overdue: boolean;
}

export interface ProductionBoardOrder {
  id: string;
  task_number: string;
  product: string;
  product_count: number;
  product_number: string;
  specification: string;
  /** 各款单位不同时为空，不能相加 */
  quantity: number | null;
  unit: string;
  priority: string;
  priority_display: string;
  status: string;
  status_display: string;
  delivery_date: string | null;
  days_to_due: number | null;
  scheduled: boolean;
  stages: BoardStage[];
}

export interface ProductionBoardOrders {
  counts: Record<'waiting' | 'working' | 'paused' | 'completed_today' | 'due_soon' | 'overdue', number>;
  /** 按交期取最急的一批，total 是全部未完成工单数 */
  items: ProductionBoardOrder[];
  total: number;
  /** 无权查看排产时，工序进度和逾期工序都不能下结论 */
  schedules_readable: boolean;
}

export interface ReportDay {
  date: string;
  quantity: number;
}

export interface ProductionBoardReports {
  today: number;
  yesterday: number;
  latest_date: string | null;
  daily: ReportDay[];
  employees: Array<{ id: string; name: string; today: number; week: number; month: number }>;
  recent: Array<{
    id: string;
    reported_at: string;
    worker: string;
    process: string;
    product: string;
    task_number: string;
    quantity: number;
    unit: string;
  }>;
}

export interface QualityDay {
  date: string;
  checked: number;
  defective: number;
}

export interface ProductionBoardQuality {
  pending: number;
  today: QualityDay;
  yesterday: QualityDay;
  daily: QualityDay[];
  reasons: Array<{ name: string; quantity: number }>;
  recent: Array<{
    id: string;
    date: string;
    factory: string;
    process: string;
    part: string;
    unit: string;
    received: number;
    /** 还没检验时为空 */
    defective: number | null;
  }>;
}

export interface ProductionBoardPayload {
  today: string;
  orders: BoardSection<ProductionBoardOrders>;
  reports: BoardSection<ProductionBoardReports>;
  quality: BoardSection<ProductionBoardQuality>;
}

export interface WarehouseBoardStock {
  raw_count: number;
  semi_count: number;
  ages: Array<{ name: string; count: number }>;
  items: Array<{
    name: string;
    specification: string;
    category: string;
    warehouse: string;
    quantity: number;
    unit: string;
    inbound_date: string | null;
  }>;
}

export interface MovementDay {
  date: string;
  count: number;
}

export interface WarehouseBoardMovement {
  id: string;
  direction: 'IN' | 'OUT';
  date: string;
  occurred_at: string;
  type: string;
  number: string;
  name: string;
  specification: string;
  warehouse: string;
  quantity: number;
  unit: string;
}

export interface WarehouseBoardMovements {
  today: number;
  today_kinds: Record<string, number>;
  daily: MovementDay[];
  ranking: Array<{ name: string; count: number }>;
  recent: WarehouseBoardMovement[];
}

export interface WarehouseBoardPayload {
  today: string;
  /** 没有对应岗位或权限时为空 */
  queues: Record<'purchase' | 'issue' | 'quality', number | null>;
  stock: BoardSection<WarehouseBoardStock>;
  inbound: BoardSection<WarehouseBoardMovements>;
  outbound: BoardSection<WarehouseBoardMovements>;
}
