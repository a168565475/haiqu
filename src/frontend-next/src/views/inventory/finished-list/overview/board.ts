import type {
  FinishedOverviewOrder,
  FinishedOverviewOrderPlace,
  FinishedOverviewStock,
  FinishedOverviewZoneStock
} from '@/types/finishedOverview';

export const columnLabels = { ready: '现在能出', week: '这周要出，没货', late: '过期了，没货' };
export type BoardColumn = keyof typeof columnLabels;

function byShipDate(a: FinishedOverviewOrder, b: FinishedOverviewOrder) {
  if (a.ship_date === b.ship_date) return 0;
  if (!a.ship_date) return 1;
  if (!b.ship_date) return -1;
  return a.ship_date < b.ship_date ? -1 : 1;
}

/** 每张单只分一次。已做完的旧单即使有现货，也不占用日常待出栏。 */
export function groupOrders(orders: FinishedOverviewOrder[]) {
  const groups: Record<BoardColumn | 'later' | 'leftover', FinishedOverviewOrder[]> = {
    ready: [],
    week: [],
    late: [],
    later: [],
    leftover: []
  };
  for (const order of orders) {
    if (order.leftover) groups.leftover.push(order);
    else if (order.ready > 0) groups.ready.push(order);
    else if (order.period === 'week') groups.week.push(order);
    else if (order.period === 'late') groups.late.push(order);
    else groups.later.push(order);
  }

  groups.ready.sort((a, b) => Number(a.period === 'late') - Number(b.period === 'late') || b.ready - a.ready);
  groups.week.sort((a, b) => byShipDate(a, b) || b.need - a.need);
  groups.late.sort((a, b) => b.need - a.need);
  groups.later.sort(byShipDate);
  groups.leftover.sort((a, b) => b.ready - a.ready);
  return groups;
}

export type OrderGroups = ReturnType<typeof groupOrders>;

export function boardDay(day: string | null, today: string, action: '要出' | '该出' | '出的') {
  if (!day) return '没定出货日';
  const label = day === today ? '今天' : `${Number(day.slice(5, 7))}月${Number(day.slice(8))}日`;
  return `${label}${action}`;
}

export function formatPlaceLocation(place: FinishedOverviewOrderPlace) {
  const location = place.location?.trim();
  return [place.zone, location === '未分库位' ? '' : location].filter(Boolean).join(' ') || '—';
}

function floorRank(zone: string) {
  if (zone === '四楼') return 0;
  return zone === '一楼' ? 1 : 2;
}

/** 楼层展示实际在库数，能出和缺口仍用接口按款计算的值。 */
export function summarizeZones(places: FinishedOverviewZoneStock[]) {
  const totals = new Map<string, number>();
  for (const place of places) {
    const zone = place.zone || '未分楼层';
    totals.set(zone, (totals.get(zone) ?? 0) + place.quantity);
  }
  return Array.from(totals, ([zone, quantity]) => ({ zone, quantity })).sort(
    (a, b) => floorRank(a.zone) - floorRank(b.zone)
  );
}

export function stockBands(stock: FinishedOverviewStock) {
  const ages = new Map(stock.ages.map(age => [age.key, age.quantity]));
  return [
    { label: '3 个月内', quantity: (ages.get('30') ?? 0) + (ages.get('90') ?? 0) },
    { label: '3 个月到 1 年', quantity: (ages.get('180') ?? 0) + (ages.get('365') ?? 0) },
    { label: '1 年以上', quantity: ages.get('more') ?? 0 }
  ];
}
