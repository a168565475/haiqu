<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import type { SelectInstance } from 'element-plus';
import { isCancel } from 'axios';
import { fetchFinanceSourceTasks, fetchFinanceStatements } from '@/api/financeStatements';
import type { FinanceSourceTask, FinanceStatement } from '@/types/financeStatements';
import { loadMessage } from '../request-error';

/** 收款来源：先选生产任务单，再选该任务的有效对账单。边输边搜，逐页加载 */
const props = defineProps<{
  mode: 'task' | 'statement';
  taskId?: string;
  selectedTask?: Pick<FinanceSourceTask, 'id' | 'task_number' | 'salesperson'>;
  selectedStatement?: FinanceStatement | null;
  disabled?: boolean;
}>();
const emit = defineEmits<{ task: [value: FinanceSourceTask]; statement: [value: FinanceStatement] }>();

const selectRef = ref<SelectInstance>();
const tasks = ref<FinanceSourceTask[]>([]);
const statements = ref<FinanceStatement[]>([]);
const query = ref('');
const page = ref(0);
const totalPages = ref(0);
const loading = ref(false);
const error = ref('');
const open = ref(false);
const current = computed(() => (props.mode === 'task' ? props.selectedTask : props.selectedStatement));
const selectedId = ref(current.value?.id);
let controller: AbortController | undefined;

const taskLabel = (task: Pick<FinanceSourceTask, 'task_number' | 'salesperson'>) =>
  `${task.task_number} · ${task.salesperson.name || '—'}`;
const currentLabel = () => (props.mode === 'task' ? taskLabel(props.selectedTask!) : props.selectedStatement!.number);
const options = computed(() => {
  const rows =
    props.mode === 'task'
      ? tasks.value.map(row => ({ id: row.id, label: taskLabel(row) }))
      : statements.value.map(row => ({ id: row.id, label: row.number }));
  if (current.value && !rows.some(row => row.id === current.value?.id)) {
    rows.unshift({ id: current.value.id, label: currentLabel() });
  }
  return rows;
});
const emptyText = computed(() => {
  if (loading.value) return '正在加载…';
  if (error.value) return error.value;
  return props.mode === 'task' ? '暂无包含有效对账单的任务' : '该任务暂无匹配的有效对账单';
});

function cancel() {
  controller?.abort();
  controller = undefined;
  loading.value = false;
}

/** 追加下一页，翻页期间新增记录造成的重复只留一份 */
function merge<Row extends { id: string }>(existing: Row[], incoming: Row[], nextPage: number) {
  if (nextPage === 1) return incoming;
  return [...new Map([...existing, ...incoming].map(row => [row.id, row])).values()];
}

async function load(nextPage = 1) {
  if (!open.value || props.disabled || (props.mode === 'statement' && !props.taskId)) return;
  controller?.abort();
  const request = new AbortController();
  controller = request;
  loading.value = true;
  error.value = '';
  const params = { q: query.value, page: nextPage, page_size: 20 };
  try {
    const result =
      props.mode === 'task'
        ? await fetchFinanceSourceTasks({ ...params, mode: 'receipt' }, request.signal)
        : await fetchFinanceStatements({ ...params, task_id: props.taskId, status: 'ACTIVE' }, request.signal);
    if (controller !== request) return;
    if (props.mode === 'task') tasks.value = merge(tasks.value, result.data as FinanceSourceTask[], nextPage);
    else statements.value = merge(statements.value, result.data as FinanceStatement[], nextPage);
    page.value = result.meta.page;
    totalPages.value = result.meta.total_pages;
  } catch (cause) {
    if (controller !== request || isCancel(cause)) return;
    error.value = loadMessage(cause, '来源加载失败，请重试。');
  } finally {
    if (controller === request) loading.value = false;
  }
}

function search(value: string) {
  query.value = value.trim();
  page.value = 0;
  totalPages.value = 0;
  tasks.value = [];
  statements.value = [];
  load();
}

function visibility(visible: boolean) {
  open.value = visible;
  if (visible) search('');
  else cancel();
}

function emitChoice(id: string) {
  if (props.disabled || loading.value || error.value) return;
  if (props.mode === 'task') {
    const value = tasks.value.find(row => row.id === id);
    if (value) emit('task', value);
    return;
  }
  const value = statements.value.find(row => row.id === id);
  if (value) emit('statement', value);
}

async function choose(id: string) {
  emitChoice(id);
  // 来源由父表单确认后回填；取消更换时仍显示原值
  await nextTick();
  selectedId.value = current.value?.id;
}

watch(
  () => current.value?.id,
  id => {
    selectedId.value = id;
  }
);
watch(
  () => props.taskId,
  () => {
    cancel();
    search('');
  }
);
watch(
  () => props.disabled,
  value => {
    if (value) cancel();
  }
);
onBeforeUnmount(cancel);
defineExpose({ select: selectRef });
</script>

<template>
  <ElSelect
    ref="selectRef"
    v-model="selectedId"
    filterable
    remote
    remote-show-suffix
    :remote-method="search"
    :loading="loading"
    :disabled="disabled || (mode === 'statement' && !taskId)"
    :placeholder="mode === 'task' ? '搜索生产任务单' : '搜索该任务的有效对账单'"
    :aria-label="mode === 'task' ? '生产任务单' : '所属对账单'"
    @visible-change="visibility"
    @change="choose"
  >
    <ElOption
      v-for="row in options"
      :key="row.id"
      :label="row.label"
      :value="row.id"
      :disabled="loading || Boolean(error)"
    />
    <template #empty>
      <div class="p-12px text-center text-secondary">{{ emptyText }}</div>
    </template>
    <template #footer>
      <div v-if="error || page < totalPages" class="flex-y-center gap-8px">
        <span v-if="error" class="text-danger" role="alert">{{ error }}</span>
        <ElButton link type="primary" :loading="loading" @click.stop="load(page + 1)">
          {{ error ? '重试' : '加载更多' }}
        </ElButton>
      </div>
    </template>
  </ElSelect>
</template>
