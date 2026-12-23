import { computed } from 'vue';
import { fetchProductionBoard } from '@/api/boards';
import { defectTrendOption, outputToday, outputTrendOption } from './chart-options';
import { noChecks, noReports, orderRows, orderScope, productionMetrics, taskRows } from './production-view';
import { useBoard } from './use-board';

/** 生产中控、产线、生产进度三个看板共用的数据和空白说明 */
export function useProductionBoard() {
  const { data, status, blocked } = useBoard(fetchProductionBoard);
  const orderData = computed(() => data.value?.orders.data);
  const reports = computed(() => data.value?.reports.data);
  const quality = computed(() => data.value?.quality.data);
  const daily = computed(() => reports.value?.daily ?? []);

  const notices = computed(() => {
    const noOrders = blocked(data.value?.orders, '生产任务');
    const noReport = blocked(data.value?.reports, '报工');
    const noQuality = blocked(data.value?.quality, '外发质检');
    const checked = quality.value?.daily.some(day => day.checked);
    return {
      orders: noOrders,
      tasks: noOrders || (orderData.value?.schedules_readable === false ? '当前账号没有查看排产的权限' : ''),
      reports: noReport,
      output: noReport || (daily.value.some(day => day.quantity) ? '' : noReports(reports.value, '本月')),
      recent: noReport || (reports.value?.recent.length ? '' : noReports(reports.value, '今日')),
      quality: noQuality,
      checks: noQuality || (checked ? '' : noChecks(quality.value)),
      reasons:
        noQuality ||
        (quality.value?.reasons.length ? '' : (checked && '本月检验的外发回货没有不良') || noChecks(quality.value))
    };
  });

  return {
    status,
    notices,
    reports,
    quality,
    metrics: computed(() => productionMetrics(data.value)),
    orders: computed(() => orderRows(orderData.value)),
    scope: computed(() => orderScope(orderData.value)),
    tasks: computed(() => taskRows(orderData.value, data.value?.today ?? '')),
    output: computed(() => ({ trend: outputTrendOption(daily.value), today: outputToday(daily.value) })),
    defects: computed(() => ({
      trend: defectTrendOption(quality.value?.daily ?? []),
      reasons: (quality.value?.reasons ?? []).map(row => ({ name: row.name, value: row.quantity }))
    }))
  };
}
