<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Search } from '@element-plus/icons-vue'
import { fetchFactoryWorkList } from '@/api/factoryWork'
import { onPageReturn } from '@/composables/usePageActive'
import { vGlassSpotlight } from '@/directives/glassSpotlight'
import type { FactoryWork } from '@/types/factoryWork'
import { taskRequestMessage } from '@/utils/taskFeedback'
import { shanghaiDateTime } from '@/views/attendance/attendancePresentation'
import { statusTone, workPriority, workStatus } from './factoryWorkPresentation'

const router = useRouter()
const items = ref<FactoryWork[]>([])
const loading = ref(true)
const error = ref('')
const keyword = ref('')
const status = ref('')
const page = ref(1)
const pageSize = 50
const scroller = ref<HTMLElement>()
const filtered = computed(() => {
  const q = keyword.value.trim().toLowerCase()
  return items.value.filter(row => {
    if (status.value === 'OVERDUE' ? !row.overdue : status.value && row.status !== status.value) return false
    return !q || [row.task_number, row.number, row.title, row.assignee, row.manager].some(field => field?.toLowerCase().includes(q))
  })
})
const visible = computed(() => filtered.value.slice((page.value - 1) * pageSize, page.value * pageSize))
let request = 0

async function load() {
  const current = ++request
  loading.value = true
  error.value = ''
  try {
    const rows = await fetchFactoryWorkList()
    if (current !== request) return
    items.value = rows
    page.value = Math.min(page.value, Math.max(1, Math.ceil(filtered.value.length / pageSize)))
  } catch (cause) {
    if (current !== request) return
    items.value = []
    error.value = taskRequestMessage(cause)
  } finally {
    if (current === request) loading.value = false
  }
}

function reset() { keyword.value = status.value = '' }
function open(id: string) { router.push({ name: 'factory-work-detail', params: { id } }) }
watch([keyword, status], () => { page.value = 1 })
watch([page, keyword, status], () => { if (scroller.value) scroller.value.scrollTop = 0 })
onMounted(load)
onPageReturn(load)
onBeforeUnmount(() => { request++ })
</script>

<template>
  <section class="erp-glass-list work-list">
    <section v-glass-spotlight class="erp-list-filter">
      <header class="erp-list-heading">
        <h1>我的工作</h1>
        <span v-if="!error && !loading" class="erp-list-count">共 {{ filtered.length }} 项</span>
      </header>
      <div class="erp-list-filters" aria-label="工作筛选">
        <el-input v-model="keyword" clearable class="search" :prefix-icon="Search"
          placeholder="生产任务单号 / 工作单号 / 标题 / 姓名" aria-label="搜索工作" />
        <el-select v-model="status" clearable placeholder="状态：全部" aria-label="工作状态">
          <el-option v-for="(label, key) in workStatus" :key="key" :value="key" :label="label" />
          <el-option value="OVERDUE" label="已逾期" />
        </el-select>
        <div class="erp-list-filter-actions">
          <el-button class="erp-button-motion" @click="reset">重置</el-button>
          <el-button class="erp-button-motion" type="primary" :loading="loading" @click="load">应用筛选</el-button>
        </div>
      </div>
    </section>

    <section class="erp-list-data" :aria-busy="loading">
      <el-alert v-if="error" type="error" :title="error" show-icon :closable="false">
        <el-button link type="primary" @click="load">重新加载</el-button>
      </el-alert>
      <div v-else class="erp-list-table-frame">
        <div ref="scroller" class="erp-list-table-scroll">
          <table class="erp-list-native-table">
            <thead><tr>
              <th>生产任务单号</th><th>工作事项</th><th>负责人</th><th>安排人</th><th>优先级</th><th>截止时间</th><th>状态</th>
            </tr></thead>
            <tbody>
              <tr v-for="row in visible" :key="row.id">
                <td data-label="生产任务单号">{{ row.task_number || '—' }}</td>
                <td class="work-title">
                  <button type="button" @click="open(row.id)">{{ row.title }}</button>
                  <small>{{ row.number }}</small>
                </td>
                <td data-label="负责人">{{ row.assignee }}</td>
                <td data-label="安排人">{{ row.manager }}</td>
                <td data-label="优先级">{{ workPriority[row.priority] }}</td>
                <td data-label="截止时间" :class="{ overdue: row.overdue }">
                  {{ shanghaiDateTime(row.due_at) }} <strong v-if="row.overdue">已逾期</strong>
                </td>
                <td data-label="状态"><el-tag :type="statusTone[row.status]">{{ workStatus[row.status] }}</el-tag></td>
              </tr>
              <tr v-if="!visible.length"><td colspan="7" class="empty" role="status">
                <template v-if="loading">正在加载工作安排…</template>
                <template v-else-if="items.length">没有符合条件的工作。<el-button link type="primary" @click="reset">清空筛选</el-button></template>
                <template v-else>暂无工作安排。<el-button link type="primary" @click="load">刷新</el-button></template>
              </td></tr>
            </tbody>
          </table>
        </div>
      </div>
      <footer v-if="!error" class="erp-list-footer">
        <el-pagination v-model:current-page="page" :page-size="pageSize" :pager-count="5" layout="prev, pager, next" :total="filtered.length" />
      </footer>
    </section>
  </section>
</template>

<style scoped lang="scss">
.work-list {
  .erp-list-heading { flex-wrap: wrap; }
  .search { width: min(280px, 100%); }
  .el-select { width: min(160px, 100%); }
  th:nth-child(2) { width: 30%; }
  th:nth-child(5) { width: 9%; }
  th:nth-child(6) { width: 18%; }
  td { overflow-wrap: anywhere; }
  .overdue { color: var(--erp-color-danger); }
  .work-title { padding-block: 6px; }
  .work-title button { padding: 0; border: 0; text-align: left; color: var(--erp-color-brand); font: inherit; font-weight: 600; background: transparent; cursor: pointer; overflow-wrap: anywhere; }
  .work-title button:hover { text-decoration: underline; }
  .work-title button:focus-visible { outline: 2px solid var(--erp-color-focus); outline-offset: 2px; }
  small { display: block; font-size: 12px; color: var(--erp-color-text-secondary); }
  .erp-list-footer { overflow-x: auto; }
}
@media (max-width: 1000px) {
  .work-list .erp-list-native-table {
    &, tbody, tr, td { display: block; }
    thead { display: none; }
    tr { padding: 10px 12px; border-bottom: 1px solid var(--erp-table-border); }
    td { height: auto; border: 0; padding: 2px 0; }
    td[data-label]::before { content: attr(data-label) '　'; color: var(--erp-color-text-secondary); }
    .work-title button { font-size: 14px; padding-block: 4px; }
  }
}
@media (max-height: 550px), (max-width: 580px) {
  .work-list { overflow: auto; }
  .work-list .erp-list-data { flex: none; }
  .work-list .erp-list-filter-actions { flex-wrap: wrap; flex-shrink: 1; }
}
</style>
