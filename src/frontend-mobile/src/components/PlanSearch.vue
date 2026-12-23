<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, useTemplateRef, watch } from 'vue'
import { fetchPlanTaskOptions } from '@/api/mobilePlans'
import type { PlanTaskOption } from '@/types/mobilePlan'

/** 点搜索框就列出本车间的任务单，输入几个字缩小范围，点中直接查询 */
const props = defineProps<{ category: string }>()
const emit = defineEmits<{ search: [] }>()
const keyword = defineModel<string>({ required: true })

const root = useTemplateRef<HTMLElement>('root')
const opened = ref(false)
const loading = ref(false)
const failed = ref(false)
const options = ref<PlanTaskOption[]>([])
/** 上次点中的单号：再点开时列出全部，方便直接换一单 */
const picked = ref('')
const query = computed(() => {
  const text = keyword.value.trim()
  return text === picked.value ? '' : text
})
let controller: AbortController | undefined
let timer: number | undefined

async function load() {
  window.clearTimeout(timer)
  controller?.abort()
  const current = new AbortController()
  controller = current
  loading.value = true
  failed.value = false
  try {
    const result = await fetchPlanTaskOptions({
      search: query.value || undefined, plan_category: props.category || undefined,
    }, current.signal)
    if (controller === current) options.value = result
  } catch {
    if (controller === current) { options.value = []; failed.value = true }
  } finally {
    if (controller === current) loading.value = false
  }
}
function open() {
  if (opened.value) return
  opened.value = true
  options.value = []
  void load()
}
function close() {
  opened.value = false
  window.clearTimeout(timer)
  controller?.abort()
  controller = undefined
  loading.value = false
}
function submit() {
  close()
  if (document.activeElement instanceof HTMLElement) document.activeElement.blur()
  emit('search')
}
function choose(option: PlanTaskOption) {
  picked.value = option.task_number
  keyword.value = option.task_number
  submit()
}
function detail(option: PlanTaskOption) {
  return [option.product_names.join('、'), option.colors.join('、')].filter(Boolean).join(' · ')
}
function closeOutside(event: Event) {
  if (opened.value && !root.value?.contains(event.target as Node)) close()
}
watch(keyword, () => {
  if (!opened.value) return
  window.clearTimeout(timer)
  timer = window.setTimeout(load, 250)
})
watch(() => props.category, close)
onMounted(() => document.addEventListener('click', closeOutside))
onUnmounted(() => {
  document.removeEventListener('click', closeOutside)
  close()
})
</script>

<template>
  <div ref="root" class="plan-search">
    <div class="task-search">
      <van-search v-model="keyword" aria-label="搜索生产任务单号、产品或颜色" placeholder="点击选择或搜索任务单" :clearable="true" autocomplete="off" @focus="open" @click-input="open" @search="submit" @clear="submit" />
      <button class="action-link" @click="submit">搜索</button>
    </div>
    <div v-if="opened" class="plan-options" role="listbox" aria-label="选择任务单">
      <p v-if="loading && !options.length" class="plan-options-note">正在读取任务单…</p>
      <p v-else-if="failed" class="plan-options-note" role="alert">任务单没读到，<button class="action-link" @click="load">点这里重试</button></p>
      <p v-else-if="!options.length" class="plan-options-note">没有找到相关任务单</p>
      <button v-for="option in options" :key="option.id" type="button" role="option" class="plan-option" :aria-selected="option.task_number === picked" @click="choose(option)">
        <strong>{{ option.task_number }}</strong>
        <span>{{ detail(option) }}</span>
      </button>
    </div>
  </div>
</template>

<style scoped>
.task-search { display: flex; align-items: center; padding: 12px; gap: 4px; }
.task-search :deep(.van-search) { flex: 1; min-width: 0; padding: 0; }
.task-search > button { flex-shrink: 0; }
.plan-search :deep(.van-search__content) { background: var(--mobile-canvas); border-radius: 8px; padding-left: 10px; }
.plan-search :deep(.van-search .van-field) { min-height: 44px; align-items: center; padding-block: 8px; }
.plan-options { max-height: 46vh; overflow-y: auto; overscroll-behavior: contain; border-top: 1px solid var(--mobile-border); }
.plan-option { display: block; width: 100%; min-height: 56px; padding: 10px 16px; border: 0; border-bottom: 1px solid var(--mobile-border); background: none; color: var(--mobile-text); font: inherit; text-align: left; }
.plan-option:active, .plan-option[aria-selected='true'] { background: var(--mobile-primary-soft); }
.plan-option strong { display: block; font-size: 16px; font-weight: 600; }
.plan-option span { display: block; margin-top: 2px; overflow: hidden; color: var(--mobile-muted); font-size: 13px; text-overflow: ellipsis; white-space: nowrap; }
.plan-options-note { margin: 0; padding: 16px; color: var(--mobile-muted); font-size: 14px; }
</style>
