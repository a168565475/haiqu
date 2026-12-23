import { formatAmount } from '@/utils/format';
import type { StatusTone } from '@/components/list/status-tone';
import type { CustomerActivitySummary, CustomerListItem, CustomerOptions } from '@/types/customer';
import type { CustomerTagTone } from '../customerListPresentation';

const tagTones: Record<CustomerTagTone, StatusTone> = {
  neutral: 'neutral',
  warning: 'waiting',
  info: 'active',
  success: 'done',
  danger: 'danger'
};

/** 共用的跟进、风险规则返回旧颜色名，这里换成统一状态颜色 */
export function toStatusTone(tone: CustomerTagTone): StatusTone {
  return tagTones[tone];
}

export function activityTag(activity: CustomerActivitySummary | null): {
  label: string;
  tone: StatusTone;
  title: string;
} {
  const label = activity?.display_name || '数据不足';
  const tones: Partial<Record<string, StatusTone>> = { ACTIVE: 'done', FOLLOW_UP: 'active', HIGH_RISK: 'danger' };
  return { label, tone: tones[activity?.activity_status ?? ''] ?? 'neutral', title: activity?.reason || label };
}

const regionNames = new Intl.DisplayNames(['zh-CN'], { type: 'region' });

export function countryName(code: string): string {
  if (!code) return '—';
  try {
    return regionNames.of(code) || code;
  } catch {
    return code;
  }
}

/** 筛选里的等级显示「A（重点客户）」；没有中文说明时用配置名称 */
export function gradeOptionLabel(grade: CustomerOptions['customer_grades'][number]): string {
  const description = grade.description?.trim();
  return description ? `${grade.item_code}（${description}）` : grade.display_name || grade.item_code;
}

export function salesAmount(row: CustomerListItem) {
  if (row.last_12m_sales_amount === null) return { text: '—', title: '近12个月暂无有效销售订单' };
  return {
    text: formatAmount(row.last_12m_sales_amount, 'CNY'),
    title: `由 ${row.last_12m_sales_order_count || 0} 张有效销售订单按汇率折算为人民币`
  };
}

export function recentOrderTitle({ recent_order: order }: CustomerListItem): string {
  if (!order) return '暂无有效销售订单';
  return `${order.order_number}·${order.status_display}·${formatAmount(order.total_amount, order.currency_code)}`;
}
