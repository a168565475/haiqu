import { describe, expect, it } from 'vitest';
import { buildTaskQuery, clearMoreFilters, moreFilterCount, newTaskFilters } from './task-query';

const query = (filters: Partial<ReturnType<typeof newTaskFilters>>) =>
  JSON.parse(
    JSON.stringify(
      buildTaskQuery({ filters: { ...newTaskFilters(), ...filters }, page: 2, pageSize: 20, ordering: '-created_at' })
    )
  );
const base = { page: 2, page_size: 20, ordering: '-created_at' };

describe('生产任务单筛选', () => {
  it('没有条件时只传分页和排序', () => {
    expect(query({})).toEqual(base);
  });

  it('产品管理和历史产品走不同参数', () => {
    expect(query({ product: 'catalog:p1' })).toEqual({ ...base, product_catalog_id: 'p1' });
    expect(query({ product: 'legacy:p2' })).toEqual({ ...base, product_id: 'p2' });
  });

  it('交期、数量校验和近 30 天', () => {
    expect(query({ delivery: ['2026-12-01', '2026-12-31'], quantity_pending: true, due_soon: true })).toEqual({
      ...base,
      delivery_from: '2026-12-01',
      delivery_to: '2026-12-31',
      quantity_pending: true,
      due_within_days: 30
    });
  });

  it('「更多筛选」计数和重置不含数量校验', () => {
    const filters = {
      ...newTaskFilters(),
      search: '椅',
      contract_number: 'A',
      follower_id: 'e',
      quantity_pending: true
    };
    expect(moreFilterCount(filters)).toBe(2);
    clearMoreFilters(filters);
    expect(filters).toEqual({ ...newTaskFilters(), search: '椅', quantity_pending: true });
  });
});
