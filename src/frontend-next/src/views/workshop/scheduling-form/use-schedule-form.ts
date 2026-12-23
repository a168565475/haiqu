import { computed, onMounted, reactive, ref } from 'vue';
import { useRoute, useRouter } from 'vue-router';
import { ElMessage } from 'element-plus';
import { AxiosError } from 'axios';
import {
  createSchedulesBatch,
  fetchSchedule,
  fetchScheduleOptions,
  fetchTaskCandidate,
  updateSchedule
} from '@/api/productionScheduling';
import { useGuidedDialog } from '@/hooks/use-guided-start';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { commonProductPlan, productPlan, scheduleWriteItem } from '@/components/productionScheduling/productPlan';
import type { BatchPlanFields, PlanCraftOption } from '@/components/productionScheduling/productPlan';
import type { ScheduleProduct, ScheduleTaskCandidate, ScheduleWriteItem } from '@/types/productionScheduling';
import { newDraft, resolvedPlan, savedDraft, validationMessage } from './draft';
import type { Draft, TaskDraft } from './draft';

function errorText(error: unknown) {
  if (!(error instanceof AxiosError)) return error instanceof Error ? error.message : '保存排产失败。';
  const data = error.response?.data as { error?: { message?: string }; detail?: string } | undefined;
  const fallback =
    error.response?.status === 412 ? '排产版本已更新。填写已保留，请先在排产列表核对。' : '保存排产失败。';
  return data?.error?.message || data?.detail || fallback;
}

/** 新增可以一次选多张任务单，每张各生成一张排产；编辑只处理一张 */
export function useScheduleForm() {
  const route = useRoute();
  const router = useRouter();
  const scheduleId = computed(() => (typeof route.params.scheduleId === 'string' ? route.params.scheduleId : ''));
  const isEditing = computed(() => Boolean(scheduleId.value));

  const loading = ref(true);
  const loadError = ref('');
  const saving = ref(false);
  const guide = useGuidedDialog();
  const errorMessage = ref('');
  const taskDialogVisible = ref(false);
  const changeTaskConfirmVisible = ref(false);
  const batchDialogVisible = ref(false);

  const selectedTasks = ref<TaskDraft[]>([]);
  const crafts = ref<PlanCraftOption[]>([]);
  const drafts = reactive<Draft[]>([]);
  const etag = ref('');
  /** 每张任务单的幂等编号，重新选到同一张时沿用 */
  const createRequestIds = ref<Record<string, string>>({});

  const { markSaved } = useUnsavedChanges(
    () => [selectedTasks.value, drafts],
    () => !loading.value
  );

  const selectedRows = computed(() => drafts.filter(item => item.selected));
  const productRows = computed(() => drafts.map(item => ({ item, plan: resolvedPlan(item) })));
  const taskRows = (taskId: string) => selectedRows.value.filter(item => item.task.id === taskId);

  function selectedPlan(task: TaskDraft) {
    const selected = taskRows(task.id);
    return isEditing.value && selected.length ? commonProductPlan(selected.map(resolvedPlan)) : task.sharedPlan;
  }

  function setSelected(item: Draft, selected: boolean) {
    // 编辑时补排的产品没有原计划，先带入当前统一填写的内容
    if (selected && isEditing.value && !item.originalPlan) {
      item.originalPlan = { ...productPlan(), ...selectedPlan(item.task) };
    }
    item.selected = selected;
  }

  function selectTasks(tasks: ScheduleTaskCandidate[]) {
    selectedTasks.value = tasks.map(task => ({ ...task, sharedPlan: productPlan() }));
    const items = selectedTasks.value.flatMap(task => (task.products || []).map(product => newDraft(task, product)));
    drafts.splice(0, drafts.length, ...items);
    createRequestIds.value = Object.fromEntries(
      tasks.map(task => [task.id, createRequestIds.value[task.id] || window.crypto.randomUUID()])
    );
  }

  function openTaskDialog() {
    if (selectedTasks.value.length && drafts.length) changeTaskConfirmVisible.value = true;
    else taskDialogVisible.value = true;
  }

  function confirmChangeTask() {
    changeTaskConfirmVisible.value = false;
    taskDialogVisible.value = true;
  }

  function applyBatch({ planned_start_date: start, planned_end_date: end, ...fields }: BatchPlanFields) {
    new Set(selectedRows.value.map(item => item.task)).forEach(task => {
      if (start) task.planned_start_date = start;
      if (end) task.planned_end_date = end;
      Object.assign(task.sharedPlan, fields);
    });
  }

  function payloadItems(taskId: string): ScheduleWriteItem[] {
    return taskRows(taskId).map(item => scheduleWriteItem(item, resolvedPlan(item)));
  }

  async function saveEditing(task: TaskDraft) {
    const result = await updateSchedule(
      scheduleId.value,
      {
        source_revision_hash: task.source_revision_hash,
        items: payloadItems(task.id),
        planned_start_date: task.planned_start_date,
        planned_end_date: task.planned_end_date
      },
      etag.value
    );
    markSaved();
    ElMessage.success('排产计划已更新');
    router.replace(`/workshop/scheduling/${result.data.id}`);
  }

  async function saveNew() {
    const { data } = await createSchedulesBatch({
      schedules: selectedTasks.value.map(task => ({
        production_task_id: task.id,
        planned_start_date: task.planned_start_date,
        planned_end_date: task.planned_end_date,
        source_revision_hash: task.source_revision_hash,
        client_request_id: createRequestIds.value[task.id]!,
        items: payloadItems(task.id)
      }))
    });
    markSaved();
    ElMessage.success(`已批量生成 ${data.length} 张排产计划`);
    router.replace(data.length === 1 ? `/workshop/scheduling/${data[0]!.id}` : '/workshop/scheduling');
  }

  async function save() {
    if (saving.value) return;
    const message = validationMessage(selectedTasks.value, selectedRows.value);
    if (message) {
      ElMessage.warning(message);
      return;
    }
    saving.value = true;
    errorMessage.value = '';
    try {
      if (isEditing.value) await saveEditing(selectedTasks.value[0]!);
      else await saveNew();
    } catch (error) {
      errorMessage.value = errorText(error);
    } finally {
      saving.value = false;
    }
  }

  /** 原单用过、现已停用的工艺仍要显示名称，但不能再选 */
  function keepRetiredCrafts(products: ScheduleProduct[]) {
    const known = new Set(crafts.value.map(craft => craft.id));
    products
      .flatMap(product => product.crafts)
      .forEach(craft => {
        if (known.has(craft.id)) return;
        crafts.value.push({ ...craft, disabled: true });
        known.add(craft.id);
      });
  }

  async function loadEditing() {
    const { data, etag: version } = await fetchSchedule(scheduleId.value);
    etag.value = version;
    const source = await fetchTaskCandidate(data.production_task_id);
    selectedTasks.value = [{ ...source, sharedPlan: commonProductPlan(data.products.map(productPlan)) }];
    const task = selectedTasks.value[0]!;
    const byLine = new Map(data.products.map(item => [item.product_line_id, item]));
    const items = (source.products || []).map(product => savedDraft(task, product, byLine.get(product.id)));
    drafts.splice(0, drafts.length, ...items);
    keepRetiredCrafts(data.products);
  }

  async function load() {
    loading.value = true;
    loadError.value = '';
    try {
      crafts.value = (await fetchScheduleOptions()).crafts;
      if (isEditing.value) await loadEditing();
      else guide(openTaskDialog);
    } catch (error) {
      loadError.value = errorText(error);
    } finally {
      loading.value = false;
    }
  }

  function cancel() {
    router.push(isEditing.value ? `/workshop/scheduling/${scheduleId.value}` : '/workshop/scheduling');
  }

  onMounted(load);

  return {
    isEditing,
    loading,
    loadError,
    saving,
    errorMessage,
    taskDialogVisible,
    changeTaskConfirmVisible,
    batchDialogVisible,
    selectedTasks,
    selectedRows,
    productRows,
    crafts,
    taskRows,
    selectedPlan,
    setSelected,
    selectTasks,
    openTaskDialog,
    confirmChangeTask,
    applyBatch,
    save,
    load,
    cancel
  };
}
