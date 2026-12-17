<script setup lang="ts">
import { ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Plus, Search } from '@element-plus/icons-vue'
import { fetchMaterialReturns } from '@/api/materialReturns'
import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import { vGlassSpotlight } from '@/directives/glassSpotlight'
import type { MaterialReturnRecord } from '@/types/materialReturn'
import { compactDecimal } from '@/utils/compactDecimal'
import { workbenchErrorMessage } from '@/utils/workbench'
import ReturnSourceColumns from './ReturnSourceColumns.vue'

const router = useRouter()
const search = ref('')
const applied = ref('')
const page = ref(1)
const pageSize = ref(20)
const rows = ref<MaterialReturnRecord[]>([])
const total = ref(0)
const loading = ref(false)
const error = ref('')
const detail = ref<MaterialReturnRecord>()
const showDetail = ref(false)
let generation = 0

async function load() {
  const current = ++generation
  loading.value = true
  error.value = ''
  try {
    const result = await fetchMaterialReturns({ search: applied.value, page: page.value, page_size: pageSize.value })
    if (current !== generation) return
    rows.value = result.data
    total.value = result.meta.total
  } catch (cause) {
    if (current !== generation) return
    rows.value = []
    total.value = 0
    error.value = workbenchErrorMessage(cause, '查询退料记录')
  } finally {
    if (current === generation) loading.value = false
  }
}
function apply() {
  applied.value = search.value.trim()
  if (page.value !== 1) page.value = 1
  else void load()
}
function open(record: MaterialReturnRecord) {
  detail.value = record
  showDetail.value = true
}
const workshopNames = (record: MaterialReturnRecord) => [...new Set(record.lines.map(line => line.workshop_name))].join('、')
watch([page, pageSize], load, { immediate: true })
</script>

<template>
  <section class="material-issue-page material-issue-list erp-glass-list">
    <section v-glass-spotlight class="erp-list-filter">
      <header class="mi-page-head erp-list-heading"><h1>退料记录</h1><ElButton type="primary" :icon="Plus" @click="router.push({ name: 'material-return-new' })">登记退料</ElButton></header>
      <form class="mi-filter-row erp-list-filters" @submit.prevent="apply">
        <ElInput v-model="search" clearable placeholder="搜索生产任务单号" aria-label="生产任务单号" :prefix-icon="Search" @clear="apply" />
        <ElButton native-type="submit" type="primary">查询</ElButton>
      </form>
    </section>
    <section class="erp-list-data">
      <ElAlert v-if="error" type="error" :closable="false" role="alert"><span>{{ error }}</span> <ElButton link @click="load">重试</ElButton></ElAlert>
      <div class="mi-table-panel erp-list-table-frame">
        <ElTable v-loading="loading" :data="rows" height="100%" row-key="id" empty-text="暂无退料记录" @row-dblclick="open">
          <ElTableColumn prop="task_number" label="生产任务单号" min-width="164" />
          <ElTableColumn prop="return_number" label="退料单号" min-width="174" />
          <ElTableColumn label="退料车间" min-width="145" show-overflow-tooltip><template #default="{ row }">{{ workshopNames(row) }}</template></ElTableColumn>
          <ElTableColumn label="材料项" width="92" align="right"><template #default="{ row }">{{ row.lines.length }}</template></ElTableColumn>
          <ElTableColumn prop="actor_name" label="登记人" min-width="110" />
          <ElTableColumn label="登记时间" min-width="180"><template #default="{ row }">{{ new Date(row.created_at).toLocaleString('zh-CN', { hour12: false }) }}</template></ElTableColumn>
          <ElTableColumn label="操作" width="88" fixed="right"><template #default="{ row }"><ElButton link type="primary" @click="open(row)">查看</ElButton></template></ElTableColumn>
        </ElTable>
      </div>
      <footer class="mi-pagination erp-list-footer"><span>共 {{ total }} 条</span><ElPagination v-model:current-page="page" v-model:page-size="pageSize" :page-sizes="[20, 50, 100]" :total="total" background layout="sizes, prev, pager, next" /></footer>
    </section>
    <AppWindowDialog v-model="showDetail" title="退料记录详情" :width="1500">
      <template v-if="detail">
        <div class="record-summary"><span>生产任务单号　<b>{{ detail.task_number }}</b></span><span>退料单号　{{ detail.return_number }}</span><span>登记人　{{ detail.actor_name }}</span></div>
        <ElTable :data="detail.lines" row-key="source_id" border>
          <ReturnSourceColumns :has-number="detail.lines.some(line => line.material_number)" show-section :show-processing="detail.lines.some(line => line.line_type === 'SEMI')" :has-registration="detail.lines.some(line => line.source_kind === 'REGISTER')" />
          <ElTableColumn v-if="detail.lines.some(line => line.weight_quantity != null)" label="实收重量（kg）" width="142" align="right"><template #default="{ row }">{{ compactDecimal(row.weight_quantity) }}</template></ElTableColumn>
          <ElTableColumn label="退料数量" width="108" align="right" fixed="right"><template #default="{ row }">{{ compactDecimal(row.quantity) }}</template></ElTableColumn>
        </ElTable>
      </template>
      <template #footer><ElButton @click="showDetail = false">关闭</ElButton></template>
    </AppWindowDialog>
  </section>
</template>

<style scoped>
.mi-filter-row :deep(.el-input) { max-width: 260px; }
.record-summary { display: flex; flex-wrap: wrap; gap: 8px 32px; margin-bottom: 14px; }
</style>
