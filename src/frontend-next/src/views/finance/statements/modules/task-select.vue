<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import type { SelectInstance } from 'element-plus';
import { isCancel } from 'axios';
import { fetchFinanceSourceTasks } from '@/api/financeStatements';
import type { FinanceSourceTask } from '@/types/financeStatements';
import { loadMessage } from '../../shared/request-error';

/** 选要对账的生产任务单，边输边搜、逐页加载；更换由父表单确认后才生效 */
const props = defineProps<{ modelValue?: FinanceSourceTask; disabled?: boolean }>();
const emit = defineEmits<{ task: [value: FinanceSourceTask] }>();

const selectRef = ref<SelectInstance>();
const options = ref<FinanceSourceTask[]>([]);
const selectedId = ref(props.modelValue?.id);
const loading = ref(false);
const error = ref('');
const query = ref('');
const page = ref(0);
const totalPages = ref(0);
const open = ref(false);
let controller: AbortController | undefined;

const visibleOptions = computed(() => {
  const current = props.modelValue;
  return current && !options.value.some(row => row.id === current.id) ? [current, ...options.value] : options.value;
});
const emptyText = computed(() => (loading.value ? '正在加载生产任务…' : error.value || '没有匹配的生产任务'));

function cancel() {
  controller?.abort();
  controller = undefined;
  loading.value = false;
}

async function load(nextPage = 1) {
  controller?.abort();
  const request = new AbortController();
  controller = request;
  loading.value = true;
  error.value = '';
  try {
    const response = await fetchFinanceSourceTasks({ q: query.value, page: nextPage, page_size: 20 }, request.signal);
    if (controller !== request) return;
    const merged = nextPage === 1 ? response.data : [...options.value, ...response.data];
    options.value = [...new Map(merged.map(row => [row.id, row])).values()];
    page.value = response.meta.page;
    totalPages.value = response.meta.total_pages;
  } catch (cause) {
    if (controller !== request || isCancel(cause)) return;
    error.value = loadMessage(cause, '任务加载失败，请重试。');
  } finally {
    if (controller === request) loading.value = false;
  }
}

function search(value: string) {
  query.value = value.trim();
  page.value = 0;
  totalPages.value = 0;
  options.value = [];
  if (open.value) load();
}

function visibility(visible: boolean) {
  open.value = visible;
  if (visible) search('');
  else cancel();
}

async function choose(id: string) {
  if (props.disabled || loading.value || error.value) return;
  const value = visibleOptions.value.find(row => row.id === id);
  if (!value) return;
  emit('task', value);
  // 父表单可能还在确认更换；取消时下拉仍显示原任务
  await nextTick();
  selectedId.value = props.modelValue?.id;
}

watch(
  () => props.modelValue?.id,
  id => {
    selectedId.value = id;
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
    :disabled="disabled"
    placeholder="搜索生产任务单"
    aria-label="生产任务单"
    @visible-change="visibility"
    @change="choose"
  >
    <ElOption
      v-for="row in visibleOptions"
      :key="row.id"
      :label="row.task_number"
      :value="row.id"
      :disabled="loading || Boolean(error)"
    >
      <span class="flex justify-between gap-16px">
        {{ row.task_number }}
        <span class="text-secondary">{{ row.salesperson.name }}</span>
      </span>
    </ElOption>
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
