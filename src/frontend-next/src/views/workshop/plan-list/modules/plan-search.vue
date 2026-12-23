<script setup lang="ts">
import { onBeforeUnmount, ref, useTemplateRef } from 'vue';
import type { AutocompleteInstance } from 'element-plus';
import { Search } from '@element-plus/icons-vue';
import { fetchPlanTaskOptions } from '@/api/productionScheduling';
import type { PlanTaskOption } from '@/types/productionScheduling';

/** 点开就列出本车间的任务单，输入几个字缩小范围，点中直接查询 */
const props = defineProps<{
  /** 与列表相同的车间、日期等条件 */
  conditions: Record<string, unknown>;
}>();
const emit = defineEmits<{ search: [] }>();
const keyword = defineModel<string>({ required: true });

type Suggestion = PlanTaskOption & { value: string };

const input = useTemplateRef<AutocompleteInstance>('input');
/** 上次点中的单号：再点开时列出全部，方便直接换一单 */
const picked = ref('');
let controller: AbortController | undefined;

async function suggest(text: string, show: (items: Suggestion[]) => void) {
  controller?.abort();
  const current = new AbortController();
  controller = current;
  const query = text.trim();
  try {
    const options = await fetchPlanTaskOptions(
      { ...props.conditions, search: query && query !== picked.value ? query : undefined },
      current.signal
    );
    if (!current.signal.aborted) show(options.map(item => ({ ...item, value: item.task_number })));
  } catch {
    // 下拉取不到时仍可手动输入查询
    if (!current.signal.aborted) show([]);
  }
}

const detail = (item: Suggestion) =>
  [item.product_names.join('、'), item.colors.join('、')].filter(Boolean).join(' · ');

function choose(item: Record<string, unknown>) {
  picked.value = String(item.value);
  keyword.value = picked.value;
  emit('search');
}

function handleEnter(event: Event | KeyboardEvent) {
  // 输入法选词时的回车不触发查询，也不能提交外层表单
  event.preventDefault();
  const { isComposing, keyCode } = event as KeyboardEvent;
  // 用方向键选中了下拉项时，由 choose 查询
  if (isComposing || keyCode === 229 || (input.value?.highlightedIndex ?? -1) >= 0) return;
  input.value?.close();
  emit('search');
}

function selectAll(event: FocusEvent) {
  (event.target as HTMLInputElement | null)?.select?.();
}

onBeforeUnmount(() => controller?.abort());
</script>

<template>
  <ElAutocomplete
    ref="input"
    v-model="keyword"
    class="list-search"
    aria-label="搜索任务单号、排产单号、产品、颜色"
    placeholder="点击选择或搜索任务单"
    popper-class="plan-search-popper"
    :fetch-suggestions="suggest"
    :debounce="200"
    :prefix-icon="Search"
    clearable
    @select="choose"
    @focus="selectAll"
    @clear="emit('search')"
    @keydown.enter="handleEnter"
  >
    <template #default="{ item }">
      <div class="py-6px leading-20px">
        <strong class="block font-600">{{ item.task_number }}</strong>
        <span class="block max-w-320px truncate text-12px text-secondary" :title="detail(item)">
          {{ detail(item) }}
        </span>
      </div>
    </template>
  </ElAutocomplete>
</template>
