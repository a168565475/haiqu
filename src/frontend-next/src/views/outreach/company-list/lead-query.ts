import type { ListState } from '@/hooks/use-list-page';
import type { OutreachQuery } from '@/types/outreach';

/** 键名就是接口参数名，也是工作台等页面带进来的地址栏参数名 */
export const newFilters = () => ({
  q: '',
  grade: '',
  status: '',
  country_code: '',
  verify_status: '',
  owner: '',
  company_type: '',
  import_batch: '',
  source_channel: '',
  search_method: '',
  developed: '',
  letter_stage: ''
});
export type LeadFilters = ReturnType<typeof newFilters>;

const moreKeys = ['verify_status', 'company_type', 'source_channel', 'search_method', 'country_code'] as const;

export const moreFilterCount = (filters: LeadFilters) => moreKeys.filter(key => filters[key]).length;

export function clearMoreFilters(filters: LeadFilters) {
  moreKeys.forEach(key => {
    filters[key] = '';
  });
}

export function toQuery({ filters, page, pageSize, ordering }: ListState<LeadFilters, string>): OutreachQuery {
  const filled = Object.entries({ ...filters, ordering }).filter(([, value]) => value);
  return { page, page_size: pageSize, ...Object.fromEntries(filled) };
}
