import { computed, ref, watch } from 'vue';
import { getMerchandiserActivity } from '@/api/merchandiserWorkbench';
import type { MerchandiserAmount, MerchandiserPeriod, MerchandiserSupplier } from '@/types/merchandiserWorkbench';
import { useRequest } from '../components/use-request';
import { dayRange, periodName } from '../components/workbench-text';

const TOP = 5;

/** 金额按接口给的十进制文本排版，不经过浮点数 */
export function money(value: MerchandiserAmount) {
  const [whole, decimal] = value.amount.split('.');
  const fraction = decimal?.replace(/0+$/, '');
  const number = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',') + (fraction ? `.${fraction}` : '');
  return value.currency === 'CNY' ? `¥${number}` : `${number} ${value.currency || '币种待核对'}`;
}

/** 当前币种的供应商从高到低；完全没有计价的也列出来，排在最后 */
export function rankSuppliers(suppliers: MerchandiserSupplier[], currency: string) {
  return suppliers
    .map(supplier => ({ supplier, amount: supplier.amounts.find(item => item.currency === currency) }))
    .filter(row => row.amount || !row.supplier.amounts.length)
    .sort((left, right) => Number(right.amount?.amount ?? -1) - Number(left.amount?.amount ?? -1));
}

export function useActivity() {
  const period = ref<MerchandiserPeriod>('month');
  const directoryOpen = ref(false);
  const expanded = ref(false);
  const currency = ref('CNY');
  const {
    data: report,
    error,
    retry
  } = useRequest([period], signal => getMerchandiserActivity(period.value, signal), '加载跟单汇总');

  watch(report, data => {
    directoryOpen.value = false;
    expanded.value = false;
    if (data && !data.amounts.some(total => total.currency === currency.value)) {
      currency.value = data.amounts[0]?.currency ?? 'CNY';
    }
  });

  const periodTitle = computed(() => periodName(period.value));
  const range = computed(() => (report.value ? dayRange(report.value.start_date, report.value.as_of) : ''));

  const ranked = computed(() => rankSuppliers(report.value?.suppliers ?? [], currency.value));
  const ranks = computed(() => {
    const largest = Number(ranked.value[0]?.amount?.amount ?? 0);
    return ranked.value.slice(0, expanded.value ? undefined : TOP).map(({ supplier, amount }) => ({
      key: supplier.id,
      name: supplier.name || '供应商名称待核对',
      note: [`${supplier.order_count} 张采购单`, supplier.unpriced_count ? `${supplier.unpriced_count} 行待计价` : '']
        .filter(Boolean)
        .join(' · '),
      value: amount ? money(amount) : '待计价',
      percent: largest && amount ? (Number(amount.amount) * 100) / largest : 0
    }));
  });
  const hiddenCount = computed(() => Math.max(0, ranked.value.length - TOP));
  const rankSummary = computed(() => {
    const total = report.value?.amounts.find(item => item.currency === currency.value);
    const amount = total ? money(total) : '待计价';
    return `${ranked.value.length} 家${report.value?.unknown_supplier_count ? '' : ` · ${amount}`}`;
  });
  const rankLabel = computed(() => {
    if (report.value?.unknown_supplier_count) return '已关联供应商';
    return report.value?.unpriced_count ? '已计价合计' : '合计';
  });
  const rankEmptyText = computed(() => {
    if (error.value) return '汇总加载失败';
    if (!report.value) return '正在加载…';
    return report.value.supplier_count === null ? '无查看权限' : '本期暂无包材供应商采购记录';
  });
  const purchaseText = computed(() => {
    if (report.value?.purchase_order_count === null) return '—';
    return report.value?.unpriced_count ? '待计价' : '0';
  });

  return {
    period,
    directoryOpen,
    expanded,
    currency,
    report,
    error,
    retry,
    periodTitle,
    range,
    ranks,
    hiddenCount,
    rankSummary,
    rankLabel,
    rankEmptyText,
    purchaseText
  };
}
