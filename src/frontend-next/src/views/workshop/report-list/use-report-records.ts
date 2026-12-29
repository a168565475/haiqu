import { computed, onBeforeUnmount, ref, watch } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { fetchReportingContext, fetchWorkReportTaskOptions, fetchWorkReportWorkshops } from '@/api/workshopReporting';
import { onPageReturn } from '@/composables/usePageActive';
import { workReportWorkshopChoices } from '@/utils/workReportWorkshopChoices';
import { guideState } from '@/components/guide/guide-start';
import { useAuthStore } from '@/stores/auth';
import type { ReportingContext, ReportingOption, WorkReport, WorkReportFilters } from '@/types/workshopReporting';
import { recordsError } from './report-format';
import { defaultWorkshopKey, findRouteWorkshop, matchingCrafts, pickCraft } from './report-scope';
import { useReportOptions } from './use-report-options';
import { useReportPage } from './use-report-page';

const scopeKeys = ['schedule_product_id', 'production_task_id', 'workshop_id', 'craft_id'] as const;
/** 固定负责一个车间的主管不显示车间下拉 */
const directorRoles: Record<string, string> = { 金工车间: 'METAL_DIRECTOR', 装配车间: 'ASSEMBLY_DIRECTOR' };

export function useReportRecords() {
  const route = useRoute();
  const router = useRouter();
  const auth = useAuthStore();

  const context = ref<ReportingContext | null>(null);
  const workshops = ref<ReportingOption[]>([]);
  const selectedWorkshopKey = ref('');
  const contextLoading = ref(false);
  let contextRequest = 0;

  const queryText = (key: (typeof scopeKeys)[number]) => {
    const value = route.query[key];
    return typeof value === 'string' ? value : '';
  };
  const scheduleProductId = computed(() => queryText('schedule_product_id'));
  const productionTaskId = computed(() => queryText('production_task_id'));
  const routeWorkshopId = computed(() => queryText('workshop_id'));
  const routeCraftId = computed(() => queryText('craft_id'));
  const routePlanCategory = computed(() => {
    const value = route.query.plan_category;
    return value === 'CUTTING' || value === 'SEWING' ? value : '';
  });
  const invalidScopeQuery = computed(() => {
    const badValue = scopeKeys.some(key => {
      const value = route.query[key];
      return value !== undefined && (typeof value !== 'string' || !value.trim());
    });
    const bothScopes = Boolean(scheduleProductId.value && productionTaskId.value);
    return badValue || bothScopes || (route.query.plan_category !== undefined && !routePlanCategory.value);
  });

  const scheduleProduct = computed(() => context.value?.schedule_product || null);
  const workshopChoices = computed(() => workReportWorkshopChoices(workshops.value));
  const selectedWorkshop = computed(() => workshopChoices.value.find(item => item.key === selectedWorkshopKey.value));
  const fixedWorkshop = computed(() => {
    const [option] = workshopChoices.value;
    if (auth.user?.is_superuser || workshopChoices.value.length !== 1) return false;
    const director = directorRoles[option.name];
    return Boolean(director && auth.user?.effective_access?.roles?.some(role => role.code === director));
  });
  const draftWorkshop = computed(() => ({
    workshop_id: selectedWorkshop.value?.workshopId,
    plan_category: selectedWorkshop.value?.planCategory
  }));

  const options = useReportOptions(draftWorkshop);
  const { selectedTasks, selectedProducts, changeWorkshop, clearSelection } = options;
  const page = useReportPage();
  const { activeFilters, errorMessage, clearReports, loadReports, showReports } = page;

  const mayReport = computed(
    () =>
      Boolean(auth.user?.is_superuser) ||
      (auth.hasPermission('workshop_reporting.add_workreport') &&
        auth.hasPermission('workshop_reporting.view_workreport'))
  );
  const canCreate = computed(() => Boolean(activeFilters.value?.schedule_product_id) && mayReport.value);
  const canEdit = computed(() => auth.user?.is_superuser || auth.hasPermission('workshop_reporting.change_workreport'));
  const canDelete = computed(
    () => Boolean(auth.user?.is_superuser) || auth.hasPermission('workshop_reporting.delete_workreport')
  );
  const activeWorkshopName = computed(() => {
    const { workshop_id: workshopId, plan_category: category } = activeFilters.value ?? {};
    const choice = workshopChoices.value.find(item => item.workshopId === workshopId && item.planCategory === category);
    return choice?.name || workshops.value.find(item => item.id === workshopId)?.name;
  });

  /** 按链接选中任务单和产品；任务单读不到时返回 false */
  async function selectRouteProducts(isCurrent: () => boolean) {
    const source = scheduleProduct.value;
    if (source) {
      const task = { id: source.production_task_id, task_number: source.task_number };
      selectedTasks.value = [task];
      selectedProducts.value = [
        {
          id: source.product_line_id,
          production_task_id: task.id,
          task_number: task.task_number,
          code: source.product_code || '',
          name: source.product_name,
          number: source.product_number
        }
      ];
      return true;
    }
    if (!productionTaskId.value) return true;
    const tasks = await fetchWorkReportTaskOptions({
      ...(routeWorkshopId.value || routePlanCategory.value ? draftWorkshop.value : {}),
      production_task_ids: [productionTaskId.value]
    });
    const task = tasks.find(item => item.id === productionTaskId.value);
    if (task && isCurrent()) selectedTasks.value = [task];
    return Boolean(task);
  }

  function routeFilters(): WorkReportFilters {
    const source = scheduleProduct.value;
    const craft = pickCraft(matchingCrafts(context.value?.crafts || [], draftWorkshop.value), routeCraftId.value);
    const fallbackCraft = source ? undefined : routeCraftId.value || undefined;
    return {
      ...draftWorkshop.value,
      production_task_id: productionTaskId.value || undefined,
      schedule_product_id: source?.id,
      craft_id: craft?.id || fallbackCraft
    };
  }

  /** 读取可看车间和链接范围；范围不成立时返回原因，不回落到其他记录 */
  async function loadScope(isCurrent: () => boolean): Promise<string> {
    const [workshopsResult, contextResult] = await Promise.allSettled([
      fetchWorkReportWorkshops(),
      scheduleProductId.value && !invalidScopeQuery.value
        ? fetchReportingContext(scheduleProductId.value, 'work_report')
        : Promise.resolve(null)
    ]);
    if (!isCurrent()) return '';
    if (workshopsResult.status === 'rejected') throw workshopsResult.reason;
    workshops.value = workshopsResult.value;
    selectedWorkshopKey.value = defaultWorkshopKey(workshopChoices.value);
    if (invalidScopeQuery.value) return '报工记录地址中的任务或车间参数无效，请重新筛选。';
    if (contextResult.status === 'rejected') throw contextResult.reason;
    context.value = contextResult.value;
    if (scheduleProductId.value && scheduleProduct.value?.id !== scheduleProductId.value) {
      return '排产产品不存在或无查看权限，请重新筛选。';
    }
    const choice = findRouteWorkshop(workshopChoices.value, context.value?.crafts || [], {
      workshopId: routeWorkshopId.value,
      craftId: routeCraftId.value,
      planCategory: routePlanCategory.value
    });
    if (choice === null) return '该车间或计划分类不在当前查看范围，请重新筛选。';
    if (choice) selectedWorkshopKey.value = choice.key;
    if (!selectedWorkshop.value) return '';
    const found = await selectRouteProducts(isCurrent);
    if (!isCurrent()) return '';
    if (!found) return '生产任务单不存在或无查看权限，请重新筛选。';
    await showReports(routeFilters());
    return '';
  }

  async function initialize() {
    contextRequest += 1;
    const requestId = contextRequest;
    const isCurrent = () => requestId === contextRequest;
    clearReports();
    changeWorkshop();
    clearSelection();
    context.value = null;
    activeFilters.value = null;
    workshops.value = [];
    selectedWorkshopKey.value = '';
    errorMessage.value = '';
    contextLoading.value = true;
    try {
      const reason = await loadScope(isCurrent);
      if (reason) errorMessage.value = reason;
    } catch (error) {
      if (isCurrent()) errorMessage.value = recordsError(error);
    } finally {
      if (isCurrent()) contextLoading.value = false;
    }
  }

  /** 仍只看链接带来的那个排产产品时，保留排产和工艺条件，才能继续新增报工 */
  function scheduleFilters(): WorkReportFilters {
    const source = scheduleProduct.value;
    const [task, ...otherTasks] = selectedTasks.value;
    const [product, ...otherProducts] = selectedProducts.value;
    if (!source || otherTasks.length || otherProducts.length) return {};
    if (task?.id !== source.production_task_id || product?.id !== source.product_line_id) return {};
    const crafts = matchingCrafts(context.value?.crafts || [], draftWorkshop.value);
    if (!crafts.length) return {};
    return { schedule_product_id: source.id, craft_id: pickCraft(crafts, routeCraftId.value)?.id };
  }

  function applyFilters() {
    if (!selectedWorkshop.value) return;
    showReports({
      ...draftWorkshop.value,
      production_task_ids: selectedTasks.value.map(item => item.id),
      product_line_ids: selectedProducts.value.map(item => item.id),
      ...scheduleFilters()
    });
  }

  function resetFilters() {
    clearSelection();
    selectedWorkshopKey.value = defaultWorkshopKey(workshopChoices.value);
    changeWorkshop();
    applyFilters();
  }

  function createReport() {
    const { schedule_product_id, workshop_id, craft_id, plan_category } = activeFilters.value ?? {};
    router.push({ name: 'work-report-new', query: { schedule_product_id, workshop_id, craft_id, plan_category } });
  }

  function editReport(report: WorkReport, guided = false) {
    const filters = activeFilters.value;
    const onlyTask = filters?.production_task_ids?.length === 1 ? report.production_task.id : undefined;
    const taskId = filters?.production_task_id || onlyTask;
    const category = filters?.plan_category;
    const query = {
      ...(taskId ? { production_task_id: taskId } : {}),
      ...(category ? { plan_category: category } : {})
    };
    router.push({
      name: 'work-report-edit',
      params: { reportId: report.id },
      ...(Object.keys(query).length ? { query } : {}),
      ...(guided ? { state: guideState } : {})
    });
  }

  function refresh() {
    if (activeFilters.value) loadReports(false);
    else initialize();
  }

  watch(
    [scheduleProductId, productionTaskId, routeWorkshopId, routeCraftId, routePlanCategory, invalidScopeQuery],
    initialize,
    { immediate: true }
  );
  onPageReturn(() => {
    if (activeFilters.value) loadReports();
  });
  onBeforeUnmount(() => {
    contextRequest += 1;
  });

  return {
    ...options,
    ...page,
    contextLoading,
    workshopChoices,
    selectedWorkshopKey,
    selectedWorkshop,
    fixedWorkshop,
    activeWorkshopName,
    mayReport,
    canCreate,
    canEdit,
    canDelete,
    applyFilters,
    resetFilters,
    createReport,
    editReport,
    refresh
  };
}
