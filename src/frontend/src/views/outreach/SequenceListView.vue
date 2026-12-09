<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Refresh, Search } from '@element-plus/icons-vue'

import { fetchSequences, outreachDate, outreachErrorMessage } from '@/api/outreach'
import { useAuthStore } from '@/stores/auth'
import type { SequenceSummary } from '@/types/outreach'
import { sequenceStatusType } from './sequenceDisplay'

const router = useRouter()
const authStore = useAuthStore()
const canView = computed(() => authStore.hasPermission('outreach.view_sequence'))

const tabs = [
  { value: 'PENDING_REVIEW', label: '待审核' },
  { value: 'ACTIVE,PAUSED', label: '发送中' },
  { value: 'COMPLETED,STOPPED', label: '已结束' },
  { value: '', label: '全部' },
]
const query = reactive({ status: 'PENDING_REVIEW', q: '', page: 1, page_size: 20 })
const loading = ref(false)
const errorMessage = ref('')
const rows = ref<SequenceSummary[]>([])
const total = ref(0)

async function load() {
  loading.value = true
  errorMessage.value = ''
  try {
    const result = await fetchSequences({ ...query })
    rows.value = result.data
    total.value = result.meta.total
  } catch (error) {
    errorMessage.value = outreachErrorMessage(error)
  } finally {
    loading.value = false
  }
}

function search() {
  query.page = 1
  void load()
}

function open(row: SequenceSummary) {
  void router.push({ name: 'outreach-sequence-review', params: { id: row.id } })
}

onMounted(() => { if (canView.value) void load() })
</script>

<template>
  <section class="outreach-page sequence-list erp-glass-list">
    <el-empty v-if="!canView" description="当前账号无权查看开发信" :image-size="72" />
    <template v-else>
      <section class="erp-list-filter">
        <header class="page-heading erp-list-heading">
          <div><h1>开发信审核</h1><p>AI 填好的开发信在这里审核；通过后按发送日自动排队发出</p></div>
          <div class="actions"><el-button class="erp-button-motion" :icon="Refresh" :loading="loading" @click="load">刷新</el-button></div>
        </header>
        <div class="filters">
          <el-radio-group v-model="query.status" @change="search">
            <el-radio-button v-for="tab in tabs" :key="tab.value" :value="tab.value">{{ tab.label }}</el-radio-button>
          </el-radio-group>
          <el-input v-model="query.q" placeholder="公司、联系人或邮箱" clearable class="keyword" :prefix-icon="Search" @keyup.enter="search" @clear="search" />
        </div>
      </section>

      <el-alert v-if="errorMessage" :title="errorMessage" type="error" show-icon :closable="false"><template #default><el-button link type="primary" @click="load">重试</el-button></template></el-alert>

      <section class="table-card erp-list-data">
        <div class="erp-list-table-frame">
          <el-table v-loading="loading" height="100%" :data="rows" row-key="id" empty-text="没有开发信" @row-click="open">
            <el-table-column label="公司" min-width="200" show-overflow-tooltip>
              <template #default="{ row }"><el-button link type="primary" @click.stop="open(row)">{{ row.company_name }}</el-button></template>
            </el-table-column>
            <el-table-column label="联系人" min-width="200" show-overflow-tooltip>
              <template #default="{ row }">{{ row.contact_name || '—' }} <span class="muted">{{ row.to_email }}</span></template>
            </el-table-column>
            <el-table-column label="版本" width="110">
              <template #default="{ row }">
                {{ row.variant === 'EXPLORATORY' ? '询问版' : '标准版' }}
                <el-tag v-if="row.needs_attention" size="small" type="warning" effect="plain">留意</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="语言" width="70" prop="language_code" />
            <el-table-column label="状态" min-width="140">
              <template #default="{ row }">
                <el-tag :type="sequenceStatusType(row.status)" effect="light">{{ row.status_label }}</el-tag>
                <div v-if="row.stop_reason" class="muted reason">{{ row.stop_reason }}</div>
              </template>
            </el-table-column>
            <el-table-column label="负责人" min-width="100"><template #default="{ row }">{{ row.owner_name || '—' }}</template></el-table-column>
            <el-table-column label="生成时间" min-width="160"><template #default="{ row }">{{ outreachDate(row.created_at) }}</template></el-table-column>
          </el-table>
        </div>
        <footer class="erp-list-footer">
          <el-pagination v-if="total" v-model:current-page="query.page" layout="total, prev, pager, next" :page-size="query.page_size" :total="total" @current-change="load" />
        </footer>
      </section>
    </template>
  </section>
</template>

<style scoped lang="scss">
.outreach-page.sequence-list.erp-glass-list {
  .page-heading { justify-content: space-between; }
  .page-heading p { margin: 0; font-size: 12px; color: var(--erp-color-text-secondary); }
  .filters { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; }
  .keyword { width: 260px; }
  .muted { font-size: 12px; color: var(--erp-color-text-secondary); }
  .reason { margin-top: 2px; line-height: 16px; white-space: normal; }
  :deep(.el-table__row) { cursor: pointer; }
}
</style>
