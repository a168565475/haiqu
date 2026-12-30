import { computed, ref } from 'vue';
import { fetchFinishedOverview } from '@/api/finishedOverview';
import { useAuthStore } from '@/stores/auth';
import { useRequest } from '@/views/workbench/components/use-request';
import type {
  FinishedGoodsOverview,
  FinishedOverviewOrder,
  FinishedOverviewOrderPlace,
  FinishedOverviewPeriod,
  FinishedOverviewZoneStock,
  FinishedPeriodKey,
  OldStockReason
} from '@/types/finishedOverview';

const DAY_MS = 86_400_000;
const UNASSIGNED_LOCATION = '未分库位';

export const PERIOD_ORDER: FinishedPeriodKey[] = ['late', 'week', 'next_week', 'later', 'undated'];

export const PERIOD_LABELS: Record<FinishedPeriodKey, string> = {
  late: '过了日期',
  week: '这周',
  next_week: '下周',
  later: '以后',
  undated: '没定日期'
};

export const OLD_STOCK_REASONS: Record<OldStockReason, string> = {
  closed: '不再出了',
  extra: '订单出够了',
  unknown: '不知道订单数',
  waiting: '订单还要'
};

export interface PeriodTile extends FinishedOverviewPeriod {
  label: string;
  until: string;
  shortOrders: number;
}

/** 2027-01-03 -> 1/3 */
export function compactDay(day: string | null | undefined): string {
  if (!day) return '—';
  const matched = day.match(/^\d{4}-(\d{2})-(\d{2})/);
  if (!matched) return day;
  return `${Number(matched[1])}/${Number(matched[2])}`;
}

export function addDays(day: string, days: number): string {
  const [year, month, date] = day.split('-').map(Number);
  if (!year || !month || !date) return day;
  return new Date(Date.UTC(year, month - 1, date) + days * DAY_MS).toISOString().slice(0, 10);
}

export function buildPeriodTiles(data: FinishedGoodsOverview): PeriodTile[] {
  const byKey = new Map(data.periods.map(row => [row.key, row]));
  const nextWeekEnd = data.week_end ? addDays(data.week_end, 7) : '';
  return PERIOD_ORDER.map(key => {
    const raw = byKey.get(key) ?? { key, orders: 0, need: 0, ready: 0, short: 0 };
    let until = '';
    if (key === 'week' && data.week_end) until = `到 ${compactDay(data.week_end)}`;
    else if (key === 'next_week' && nextWeekEnd) until = `到 ${compactDay(nextWeekEnd)}`;
    const shortOrders = data.orders.filter(order => order.period === key && order.short > 0).length;
    return { ...raw, label: PERIOD_LABELS[key], until, shortOrders };
  });
}

function locationName(place: FinishedOverviewOrderPlace) {
  const location = place.location?.trim();
  return location && location !== UNASSIGNED_LOCATION ? location : '';
}

/** 同一层的不同库位、品名、颜色只在这里合计，明细仍逐条显示。 */
export function summarizeZones(places: FinishedOverviewOrderPlace[]) {
  const totals = new Map<string, FinishedOverviewZoneStock & { locations: Set<string> }>();
  for (const item of places) {
    const zone = item.zone || '未分楼层';
    const floor = totals.get(zone) ?? { zone, quantity: 0, locations: new Set<string>() };
    floor.quantity += item.quantity;
    floor.locations.add(locationName(item));
    totals.set(zone, floor);
  }
  return [...totals.values()].map(({ zone, quantity, locations }) => {
    const named = [...locations].filter(Boolean);
    return { zone, quantity, locations: named, hasUnassigned: locations.has('') };
  });
}

export function formatPlaceLocation(place: FinishedOverviewOrderPlace): string {
  return [place.zone, locationName(place)].filter(Boolean).join(' ') || '—';
}

interface DispatchDay {
  date: string | null;
  need: number;
  orders: FinishedOverviewOrder[];
}

function byDate(orders: FinishedOverviewOrder[]) {
  const days = new Map<string | null, DispatchDay>();
  for (const order of orders) {
    const date = order.ship_date;
    const day: DispatchDay = days.get(date) ?? { date, need: 0, orders: [] };
    day.need += order.need;
    day.orders.push(order);
    days.set(date, day);
  }
  return [...days.values()];
}

/** 按出货日拣货。过了日期、没定日期的单先分清是否还差货，组内保持接口顺序。 */
export function dispatchGroups(period: FinishedPeriodKey, orders: FinishedOverviewOrder[]) {
  if (period !== 'late' && period !== 'undated') return [{ label: '', count: orders.length, days: byDate(orders) }];
  return [
    { label: '还差货', rows: orders.filter(order => order.short > 0) },
    { label: '货够了', rows: orders.filter(order => order.short === 0) }
  ]
    .filter(group => group.rows.length)
    .map(({ label, rows }) => ({ label, count: rows.length, days: byDate(rows) }));
}

/** 在库全是旧货时，即使有任务单也按入库批次出库。 */
export function overviewOutboundQuery(order: FinishedOverviewOrder): Record<string, string> | null {
  if (order.receipt_ids.length) return { receipt_ids: order.receipt_ids.join(',') };
  if (order.task_id) return { production_task_id: order.task_id };
  return null;
}

export function useFinishedOverview() {
  const auth = useAuthStore();
  const { data, error, retry, refresh } = useRequest(
    [() => auth.identityGeneration],
    fetchFinishedOverview,
    '加载成品概况'
  );
  const selectedPeriod = ref<FinishedPeriodKey>('week');

  const periods = computed(() => (data.value ? buildPeriodTiles(data.value) : []));
  const currentPeriod = computed(() => periods.value.find(row => row.key === selectedPeriod.value));
  const periodOrders = computed(() =>
    (data.value?.orders ?? []).filter(order => order.period === selectedPeriod.value)
  );

  return {
    data,
    error,
    retry,
    refresh,
    selectedPeriod,
    periods,
    currentPeriod,
    periodOrders
  };
}
