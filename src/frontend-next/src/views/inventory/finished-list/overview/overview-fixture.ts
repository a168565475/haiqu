import type { FinishedGoodsOverview } from '@/types/finishedOverview';

export function sampleOverview(overrides: Partial<FinishedGoodsOverview> = {}): FinishedGoodsOverview {
  return {
    as_of: '2037-12-30',
    week_start: '2037-12-28',
    week_end: '2038-01-03',
    stock: {
      total: 5000,
      orders: 12,
      old: 3200,
      extra: 800,
      unknown: 600,
      ages: [
        { key: '30', name: '30 天内', quantity: 1000 },
        { key: '90', name: '31–90 天', quantity: 800 },
        { key: '180', name: '91–180 天', quantity: 700 },
        { key: '365', name: '半年到一年', quantity: 1500 },
        { key: 'more', name: '一年以上', quantity: 1000 }
      ],
      places: [
        { zone: '一楼', quantity: 3000 },
        { zone: '四楼', quantity: 2000 }
      ]
    },
    periods: [
      { key: 'late', orders: 1, need: 900, ready: 500, short: 400 },
      { key: 'week', orders: 2, need: 1300, ready: 1100, short: 200 },
      { key: 'next_week', orders: 0, need: 0, ready: 0, short: 0 },
      { key: 'later', orders: 1, need: 400, ready: 0, short: 400 },
      { key: 'undated', orders: 0, need: 0, ready: 0, short: 0 }
    ],
    orders: [
      {
        key: 'T8999',
        number: 'T8999',
        period: 'late',
        leftover: false,
        ship_date: '2037-12-20',
        products: '测试旧款甲',
        ordered: 1000,
        shipped: 100,
        stock: 500,
        need: 900,
        ready: 500,
        short: 400,
        extra: 0,
        places: [{ zone: '一楼', location: '未分库位', product: '测试旧款甲', color: '试验黑', quantity: 500 }],
        task_id: null,
        legacy_id: 'legacy-1',
        receipt_ids: ['rec-1', 'rec-2'],
        note: ''
      },
      {
        key: 'T9001',
        number: 'HTT9001',
        period: 'week',
        leftover: false,
        ship_date: '2037-12-31',
        products: '测试款乙',
        ordered: 1000,
        shipped: 200,
        stock: 600,
        need: 800,
        ready: 600,
        short: 200,
        extra: 0,
        places: [
          { zone: '一楼', location: 'TEST-A2', product: '测试款乙', color: '试验蓝', quantity: 400 },
          { zone: '四楼', location: '未分库位', product: '测试款乙', color: '试验灰', quantity: 200 }
        ],
        task_id: 'task-1',
        legacy_id: null,
        receipt_ids: [],
        note: ''
      },
      {
        key: 'T9002',
        number: 'T9002',
        period: 'week',
        leftover: false,
        ship_date: '2038-01-02',
        products: '测试款丙',
        ordered: 500,
        shipped: 0,
        stock: 500,
        need: 500,
        ready: 500,
        short: 0,
        extra: 0,
        places: [{ zone: '四楼', location: '未分库位', product: '测试款丙', color: '测试黄', quantity: 500 }],
        task_id: null,
        legacy_id: 'legacy-2',
        receipt_ids: ['rec-9'],
        note: '先发这一批'
      },
      {
        key: 'T9003',
        number: 'HTT9003',
        period: 'later',
        leftover: false,
        ship_date: '2038-01-20',
        products: '测试款丁',
        ordered: 400,
        shipped: 0,
        stock: 0,
        need: 400,
        ready: 0,
        short: 400,
        extra: 0,
        places: [],
        task_id: 'task-3',
        legacy_id: null,
        receipt_ids: [],
        note: ''
      }
    ],
    closed_orders: [],
    old_stock: Array.from({ length: 12 }, (_, idx) => ({
      key: `T800${idx}`,
      number: `T800${idx}`,
      products: `库存品${idx}`,
      quantity: 300 - idx * 20,
      days: 400 - idx * 10,
      zones: idx % 2 === 0 ? '一楼、四楼' : '四楼',
      reason: (['extra', 'unknown', 'waiting'] as const)[idx % 3]!
    })),
    shipped: {
      today: 100,
      week: 700,
      month: 3000,
      months: Array.from({ length: 12 }, (_, index) => ({
        month: `2037-${String(index + 1).padStart(2, '0')}`,
        quantity: index === 11 ? 3000 : index * 100
      })),
      partial: Array.from({ length: 11 }, (_, idx) => ({
        key: `P${idx}`,
        number: `HTP${idx}`,
        products: '测试款乙',
        ordered: 1000,
        shipped: 200,
        stock: 600,
        short: 200
      })),
      recent: Array.from({ length: 12 }, (_, idx) => ({
        id: `out-${idx}`,
        number: `LS-OUT-000${idx}`,
        date: '2037-12-29',
        order: `T90${idx}`,
        products: '测试款乙',
        quantity: 96,
        by: '张三'
      }))
    },
    ...overrides
  };
}
