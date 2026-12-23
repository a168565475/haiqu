<script setup lang="ts">
import { ref, watch } from 'vue'
import { ElButton, ElOption, ElSelect } from 'element-plus'
import { getJournalStatistics, journalError } from '@/api/workJournals'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import type { JournalCycle } from '@/types/workJournals'
import { shanghaiDateTime } from '@/views/attendance/attendancePresentation'

const props = defineProps<{ date: string; templates: [string, string][]; initialTemplate: string }>()
const open = defineModel<boolean>({ required: true })
const emit = defineEmits<{ denied: [error: ReturnType<typeof journalError>] }>()
const template = ref(props.initialTemplate)
const selectOpen = ref(false)
const cycles = ref<JournalCycle[]>([])
const error = ref('')
const loading = ref(false)
const revision = ref(0)
const groups = [['submitted', '已提交'], ['late', '其中迟交'], ['missing', '未提交']] as const
const format = (timestamp: number) => shanghaiDateTime(new Date(timestamp * 1000).toISOString()).slice(0, 16)

watch(open, shown => {
  if (shown) template.value = props.initialTemplate
  else {
    selectOpen.value = false
    cycles.value = []
  }
})

watch([open, template, revision], async ([shown, id], _, onCleanup) => {
  if (!shown) return
  const controller = new AbortController()
  onCleanup(() => controller.abort())
  loading.value = true
  error.value = ''
  try {
    const result = await getJournalStatistics(props.date, id, controller.signal)
    if (!controller.signal.aborted) cycles.value = result
  } catch (failure) {
    if (controller.signal.aborted) return
    const reason = journalError(failure)
    if (reason.denied) emit('denied', reason)
    else error.value = reason.message
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}, { immediate: true })
</script>

<template>
  <AppWindowDialog v-model="open" title="提交统计" :width="680" :min-width="280" :minimizable="false" destroy-on-close>
    <div class="statistics">
      <div class="controls" @keydown.esc.capture="!selectOpen && (open = false)">
        <ElSelect v-model="template" aria-label="统计模板" filterable @visible-change="selectOpen = $event">
          <ElOption v-for="[id, name] in templates" :key="id" :value="id" :label="name" :title="name" />
        </ElSelect>
        <span>查询日期 {{ date }}</span>
      </div>
      <p v-if="loading" role="status">正在读取统计…</p>
      <p v-else-if="error" role="alert">{{ error }} <ElButton @click="revision++">重试</ElButton></p>
      <p v-else-if="!cycles.length">企业微信暂未返回该模板的汇总结果，请稍后再查。</p>
      <section v-for="cycle in cycles" v-else :key="cycle.start">
        <h3>企微统计周期 <span>按模板统计全部成员，不受列表筛选影响</span></h3>
        <p>{{ format(cycle.start) }} 至 {{ format(cycle.end) }}</p>
        <div v-for="[key, label] in groups" :key="key" class="stat-row">
          <strong>{{ label }} <b :class="{ warn: cycle[key].length && key !== 'submitted' }">{{ cycle[key].length }}</b> 人</strong>
          <span>{{ cycle[key].join('、') || '—' }}</span>
        </div>
      </section>
    </div>
  </AppWindowDialog>
</template>

<style scoped>
.statistics { font-size: 13px; color: var(--erp-color-text-primary); line-height: 22px; }
.controls { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 16px; margin-bottom: 18px; }
.controls .el-select { width: min(320px, 100%); }
.controls span, p { color: var(--erp-color-text-secondary); }
h3 { margin: 0; font-size: 14px; }
h3 span { display: inline-block; margin-left: 8px; font-size: 12px; font-weight: 400; color: var(--erp-color-text-secondary); }
p { margin: 4px 0 14px; }
section + section { margin-top: 20px; }
.stat-row { display: grid; grid-template-columns: 112px 1fr; gap: 12px; padding: 12px 0; border-top: 1px solid var(--erp-color-border); overflow-wrap: anywhere; }
strong { font-weight: 500; }
b { margin: 0 2px; color: var(--erp-color-brand); }
.warn { color: var(--erp-color-warning); }
</style>
