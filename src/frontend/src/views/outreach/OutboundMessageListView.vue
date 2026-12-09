<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { Refresh, Search } from '@element-plus/icons-vue'

import { fetchOutboundMessages, fetchOutboundStatuses, outreachDate } from '@/api/outreach'
import { useOutreachList } from '@/composables/useOutreachList'
import { useAuthStore } from '@/stores/auth'
import type { OutreachChoice } from '@/types/outreach'

const authStore = useAuthStore()
const canView = computed(() => authStore.hasPermission('mailer.view_outboundmessage'))
const list = useOutreachList(fetchOutboundMessages, { q: '', status: '' })
const { rows, total, page, pageSize, loading, errorMessage, filters } = list
const statuses = ref<OutreachChoice[]>([])

onMounted(async () => {
  if (!canView.value) return
  await Promise.all([
    fetchOutboundStatuses().then(value => { statuses.value = value }).catch(() => undefined),
    list.load(),
  ])
})
</script>

<template>
  <section class="outreach-page erp-glass-list">
    <el-empty v-if="!canView" description="当前账号无权查看发送记录" :image-size="72" />
    <template v-else>
      <section class="erp-list-filter">
        <header class="page-heading erp-list-heading">
          <div><h1>发送记录</h1><p>系统发出的每一封开发信</p></div>
        </header>
        <section class="filter-panel erp-list-filters">
          <el-input v-model="filters.q" :prefix-icon="Search" clearable placeholder="搜索收件人 / 主题" @keyup.enter="list.search" />
          <el-select v-model="filters.status" clearable placeholder="状态：全部"><el-option v-for="item in statuses" :key="item.value" :label="item.label" :value="item.value" /></el-select>
          <div class="erp-list-filter-actions"><el-button class="erp-button-motion" @click="list.reset">重置</el-button><el-button class="erp-button-motion" type="primary" @click="list.search">查询</el-button></div>
        </section>
      </section>

      <el-alert v-if="errorMessage" :title="errorMessage" type="error" show-icon :closable="false"><template #default><el-button link type="primary" @click="list.load">重试</el-button></template></el-alert>

      <section class="table-card erp-list-data">
        <div class="table-toolbar erp-list-toolbar"><span>共 {{ total }} 封</span><el-button class="erp-button-motion" :icon="Refresh" :loading="loading" @click="list.load">刷新</el-button></div>
        <div class="erp-list-table-frame">
          <el-table v-loading="loading" height="100%" :data="rows" row-key="id" empty-text="还没有发出过邮件">
            <el-table-column label="收件人" min-width="220" prop="to_address" show-overflow-tooltip />
            <el-table-column label="主题" min-width="260" prop="subject" show-overflow-tooltip />
            <el-table-column label="发件邮箱" min-width="200" prop="from_address" show-overflow-tooltip />
            <el-table-column label="状态" width="100" prop="status_label" />
            <el-table-column label="发送时间" min-width="170"><template #default="{ row }">{{ outreachDate(row.sent_at) }}</template></el-table-column>
            <el-table-column label="错误" min-width="120"><template #default="{ row }">{{ row.error_code || '—' }}</template></el-table-column>
          </el-table>
        </div>
        <footer class="erp-list-footer">
          <el-pagination v-if="total" v-model:current-page="page" v-model:page-size="pageSize" :page-sizes="[20, 50, 100]" :total="total" layout="total, sizes, prev, pager, next" @change="list.load" />
        </footer>
      </section>
    </template>
  </section>
</template>

<style scoped lang="scss">
.outreach-page.erp-glass-list {
  .page-heading p { margin: 0; font-size: 12px; color: var(--erp-color-text-secondary); }
  .filter-panel > :deep(.el-input) { width: 286px; }
  .filter-panel > :deep(.el-select) { width: 150px; }
  .table-toolbar { justify-content: space-between; font-size: 12px; }
}
</style>
