import { computed, ref, watch } from 'vue';
import { getPurchaseWorkbenchSpend } from '@/api/purchaseWorkbench';
import type { PurchaseSpendCurrency, PurchaseWorkbenchSpend, SpendPeriod } from '@/types/purchaseWorkbench';
import { amountStatus, currencyName, formatSpend } from './spend';

export const spendPeriods = [
  { value: 'month', name: '本月', label: '本月' },
  { value: 'quarter', name: '本季度', label: '本季' },
  { value: 'year', name: '本年度', label: '本年' }
] as const;

/** 本月、本季、本年三段采购额分开读取，一段失败不影响其他两段 */
export function useSpend(asOf: () => string) {
  const reports = ref<Partial<Record<SpendPeriod, PurchaseWorkbenchSpend>>>({});
  const failed = ref<SpendPeriod[]>([]);
  const attempt = ref(0);
  const selectedCurrency = ref('CNY');

  watch(
    [asOf, attempt],
    ([date], _previous, onCleanup) => {
      const request = new AbortController();
      onCleanup(() => request.abort());
      reports.value = {};
      failed.value = [];
      spendPeriods.forEach(async ({ value: period }) => {
        try {
          const data = await getPurchaseWorkbenchSpend(period, date, request.signal);
          if (!request.signal.aborted) reports.value[period] = data;
        } catch {
          if (!request.signal.aborted) failed.value.push(period);
        }
      });
    },
    { immediate: true }
  );

  function retry() {
    attempt.value += 1;
  }

  const currencies = computed(() =>
    [...new Set(Object.values(reports.value).flatMap(report => report.currencies.map(item => item.currency)))].sort()
  );
  const currency = computed({
    get: () =>
      currencies.value.includes(selectedCurrency.value) || !currencies.value.length
        ? selectedCurrency.value
        : currencies.value[0],
    set: value => {
      selectedCurrency.value = value;
    }
  });
  const values = computed<Partial<Record<SpendPeriod, PurchaseSpendCurrency>>>(() =>
    Object.fromEntries(
      Object.entries(reports.value).map(([period, report]) => [
        period,
        report.currencies.find(item => item.currency === currency.value)
      ])
    )
  );
  /** 三段里有过万的就统一按“万”显示，方便对比 */
  const divisor = computed(() =>
    Object.values(values.value).some(item => Number(item?.amount || 0) >= 10_000) ? 10_000 : 1
  );
  const unit = computed(
    () => (divisor.value === 10_000 ? '万' : '') + (currency.value === 'CNY' ? '元' : currencyName(currency.value))
  );

  const formatMoney = (value: string | number) => formatSpend(Number(value) / divisor.value);
  const statusOf = (period: SpendPeriod) => amountStatus(reports.value[period], values.value[period]);
  function stateLabel(period: SpendPeriod) {
    if (failed.value.includes(period)) return '加载失败';
    return reports.value[period] ? '' : '加载中…';
  }

  return { reports, failed, retry, currencies, currency, values, divisor, unit, formatMoney, statusOf, stateLabel };
}
