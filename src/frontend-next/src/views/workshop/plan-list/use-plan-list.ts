import { computed, onMounted, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { isAxiosError, isCancel } from 'axios';
import { fetchScheduleItems, fetchSchedulePlanCategories } from '@/api/productionScheduling';
import { fetchPlanWageStatuses } from '@/api/workshopReporting';
import { onPageReturn } from '@/composables/usePageActive';
import { formatDate } from '@/utils/format';
import type { PlanCategory, ScheduleItem } from '@/types/productionScheduling';
import type { PlanWageStatus } from '@/types/workshopReporting';
import { workshopPlanTasks } from '../workshopPlanTasks';
import { planConfigs, planTabs } from './plan-config';
import { IDENTITY_CHANGED } from './use-pending-receipt';
import type { PendingReceipt } from './use-pending-receipt';

/** 工价状态接口一次最多查这么多个排产产品 */
const WAGE_BATCH = 100;

const queryText = (value: unknown) => (typeof value === 'string' ? value : '');

/** 四个车间共用的计划列表：可见车间、筛选、分页和工价状态 */
export function usePlanList(owned: PendingReceipt['owned']) {
  const route = useRoute();
  const router = useRouter();

  const config = computed(() => planConfigs[String(route.name)] ?? planConfigs['workshop-metalworking-plan']!);
  const activePlanName = computed(() => String(route.name || 'workshop-metalworking-plan'));
  const planCategories = ref<PlanCategory[] | null>(null);
  const availablePlanTabs = computed(() => planTabs.filter(tab => planCategories.value?.includes(tab.category)));

  const rows = ref<ScheduleItem[]>([]);
  const tasks = computed(() => workshopPlanTasks(rows.value));
  const wageStatuses = ref<Record<string, PlanWageStatus>>({});
  const loading = ref(false);
  const total = ref(0);
  const page = ref(1);
  const pageSize = ref(50);
  const search = ref(queryText(route.query.search));
  const dateRange = ref<string[]>([]);
  const errorMessage = ref('');
  const wageStatusError = ref('');
  const assignmentsOpen = ref(false);

  let latest = 0;
  let appliedSearch = search.value.trim();
  const outdated = (request: number) => !owned.isCurrent() || request !== latest;

  function errorText(cause: unknown) {
    const fallback = `${config.value.title}加载失败。`;
    return isAxiosError(cause) ? cause.response?.data?.error?.message || fallback : fallback;
  }

  function clearRows() {
    rows.value = [];
    total.value = 0;
  }

  async function loadCategories(request: number) {
    if (planCategories.value !== null) return;
    const categories = await fetchSchedulePlanCategories();
    owned.assertCurrent();
    if (request === latest) planCategories.value = categories;
  }

  /** 没有当前车间权限时，转到第一个能看的车间 */
  async function openAllowedPlan() {
    clearRows();
    wageStatuses.value = {};
    wageStatusError.value = '';
    errorMessage.value = '';
    const [first] = availablePlanTabs.value;
    if (first && (await router.replace({ name: first.routeName, query: route.query }))) {
      errorMessage.value = '无法打开已授权的作业计划，请重试。';
    }
  }

  async function loadWageStatuses(items: ScheduleItem[], request: number) {
    try {
      owned.assertCurrent();
      const productionDate = formatDate(new Date().toISOString());
      const batches = Array.from({ length: Math.ceil(items.length / WAGE_BATCH) }, (_, index) =>
        items.slice(index * WAGE_BATCH, (index + 1) * WAGE_BATCH)
      );
      const statuses = await Promise.all(
        batches.map(batch =>
          fetchPlanWageStatuses({
            schedule_product_ids: batch.map(item => item.id).join(','),
            production_date: productionDate,
            plan_category: config.value.category
          })
        )
      );
      owned.assertCurrent();
      if (request !== latest) return;
      wageStatuses.value = Object.fromEntries(statuses.flat().map(item => [item.schedule_product_id, item]));
      wageStatusError.value = '';
    } catch (cause) {
      if (isCancel(cause) || outdated(request)) return;
      wageStatuses.value = {};
      wageStatusError.value = '工价状态加载失败，报工入口已停用，请刷新重试。';
    }
  }

  /** 列表和搜索下拉共用的条件 */
  const searchConditions = computed(() => ({
    category: config.value.category,
    date_from: dateRange.value[0] || undefined,
    date_to: dateRange.value[1] || undefined,
    schedule_id: route.query.schedule_id || undefined,
    schedule_product_id: route.query.schedule_product_id || undefined
  }));

  async function loadItems(request: number) {
    const result = await fetchScheduleItems({
      ...searchConditions.value,
      page_by: 'task',
      page: page.value,
      page_size: pageSize.value,
      search: appliedSearch || undefined
    });
    owned.assertCurrent();
    if (request !== latest) return;
    rows.value = result.data;
    total.value = result.meta.total;
    errorMessage.value = '';
    wageStatuses.value = {};
    wageStatusError.value = '';
    if (result.data.length) await loadWageStatuses(result.data, request);
  }

  /** 按已应用的搜索词重新读取，不带上搜索框里还没确认的内容 */
  async function loadPlan() {
    if (!owned.isCurrent()) {
      errorMessage.value = IDENTITY_CHANGED;
      return;
    }
    latest += 1;
    const request = latest;
    loading.value = true;
    try {
      await loadCategories(request);
      if (request !== latest) return;
      if (planCategories.value?.includes(config.value.category)) await loadItems(request);
      else await openAllowedPlan();
    } catch (cause) {
      if (isCancel(cause) || outdated(request)) return;
      clearRows();
      errorMessage.value = errorText(cause);
    } finally {
      if (!outdated(request)) loading.value = false;
    }
  }

  function load() {
    appliedSearch = search.value.trim();
    return loadPlan();
  }

  function apply() {
    page.value = 1;
    return load();
  }

  function reset() {
    search.value = '';
    dateRange.value = [];
    return apply();
  }

  function changePage(value: number) {
    page.value = value;
    return load();
  }

  function changePageSize(value: number) {
    pageSize.value = value;
    return apply();
  }

  /** 返回 false 让页签停在原处：目标车间由另一个页面承载，本页高亮仍由自己的路由决定 */
  function changePlan(name: string | number) {
    const target = availablePlanTabs.value.find(tab => tab.routeName === String(name));
    if (!target) return false;
    if (target.routeName === activePlanName.value) return true;
    const { search: _search, ...query } = route.query;
    const keyword = search.value.trim();
    router.push({ name: target.routeName, query: keyword ? { ...query, search: keyword } : query });
    return false;
  }

  watch(
    [() => route.name, () => route.query.search, () => route.query.schedule_id, () => route.query.schedule_product_id],
    () => {
      assignmentsOpen.value = false;
      search.value = queryText(route.query.search);
      dateRange.value = [];
      apply();
    }
  );

  onMounted(load);
  onPageReturn(loadPlan);

  return {
    config,
    activePlanName,
    planCategories,
    availablePlanTabs,
    tasks,
    wageStatuses,
    loading,
    total,
    page,
    pageSize,
    search,
    dateRange,
    searchConditions,
    errorMessage,
    wageStatusError,
    assignmentsOpen,
    load,
    apply,
    reset,
    changePage,
    changePageSize,
    changePlan
  };
}

export type PlanList = ReturnType<typeof usePlanList>;
