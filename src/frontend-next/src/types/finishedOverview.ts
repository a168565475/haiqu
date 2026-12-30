export type FinishedPeriodKey = 'late' | 'week' | 'next_week' | 'later' | 'undated';

export type OldStockReason = 'closed' | 'extra' | 'unknown' | 'waiting';

export interface FinishedOverviewAge {
  key: '30' | '90' | '180' | '365' | 'more';
  name: string;
  quantity: number;
}

export interface FinishedOverviewZoneStock {
  zone: string;
  quantity: number;
}

export interface FinishedOverviewStock {
  total: number;
  orders: number;
  old: number;
  extra: number;
  unknown: number;
  ages: FinishedOverviewAge[];
  places: FinishedOverviewZoneStock[];
}

export interface FinishedOverviewPeriod {
  key: FinishedPeriodKey;
  orders: number;
  need: number;
  ready: number;
  short: number;
}

export interface FinishedOverviewOrderPlace {
  zone: string;
  location: string;
  product: string;
  color: string;
  quantity: number;
}

export interface FinishedOverviewOrder {
  key: string;
  number: string;
  period: FinishedPeriodKey;
  leftover: boolean;
  ship_date: string | null;
  products: string;
  ordered: number | null;
  shipped: number;
  stock: number;
  need: number;
  ready: number;
  short: number;
  extra: number | null;
  places: FinishedOverviewOrderPlace[];
  task_id: string | null;
  legacy_id: string | null;
  receipt_ids: string[];
  note: string;
}

export interface FinishedOverviewClosedOrder {
  legacy_id: string;
  key: string;
  number: string;
  products: string;
  ship_date: string | null;
  ordered: number | null;
  shipped: number;
  stock: number;
}

export interface FinishedOverviewOldStock {
  key: string;
  number: string;
  products: string;
  quantity: number;
  days: number;
  zones: string;
  reason: OldStockReason;
}

export interface FinishedOverviewShippedMonth {
  month: string;
  quantity: number;
}

export interface FinishedOverviewPartialOrder {
  key: string;
  number: string;
  products: string;
  ordered: number;
  shipped: number;
  stock: number;
  short: number;
}

export interface FinishedOverviewRecentOutbound {
  id: string;
  number: string;
  date: string | null;
  order: string;
  products: string;
  quantity: number;
  by: string;
}

export interface FinishedOverviewShipped {
  today: number;
  week: number;
  month: number;
  months: FinishedOverviewShippedMonth[];
  partial: FinishedOverviewPartialOrder[];
  recent: FinishedOverviewRecentOutbound[];
}

export interface FinishedGoodsOverview {
  as_of: string;
  week_start: string;
  week_end: string;
  stock: FinishedOverviewStock;
  periods: FinishedOverviewPeriod[];
  orders: FinishedOverviewOrder[];
  closed_orders: FinishedOverviewClosedOrder[];
  old_stock: FinishedOverviewOldStock[];
  shipped: FinishedOverviewShipped | null;
}

export interface LegacyFinishedOrder {
  id: string;
  order_number: string;
  order_quantity: number | null;
  ship_date: string | null;
  closed: boolean;
  note: string;
}

export interface LegacyFinishedOrderPatch {
  order_quantity?: number | null;
  ship_date?: string | null;
  closed?: boolean;
}

export interface VersionedLegacyFinishedOrder {
  data: LegacyFinishedOrder;
  etag: string;
}
