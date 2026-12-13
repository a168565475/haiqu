<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { Refresh, Search } from '@element-plus/icons-vue'

import { fetchInboundMails, fetchInboundSummary, outreachDate } from '@/api/outreach'
import { useOutreachList } from '@/composables/useOutreachList'
import { useAuthStore } from '@/stores/auth'
import type { InboundMail, OutreachChoice } from '@/types/outreach'

import InboundDetailDialog from './InboundDetailDialog.vue'
import { inboundCategoryTone } from './inboundDisplay'

const authStore = useAuthStore()
const canView = computed(() => authStore.hasPermission('outreach.view_inboundlink'))
const list = useOutreachList(fetchInboundMails, { q: '', category: '', handled: 'false', ai_label: '' })
const route = useRoute()
list.applyQuery(route.query)
const { rows, total, page, pageSize, loading, errorMessage, filters } = list
const categories = ref<OutreachChoice[]>([])
const unhandled = ref(0)
const detailVisible = ref(false)
const currentId = ref<string | null>(null)

async function refreshSummary() {
  try {
    const summary = await fetchInboundSummary()
    categories.value = summary.categories.filter(item => item.value !== 'UNCLASSIFIED')
    unhandled.value = summary.unhandled
  } catch {
    // 列表本身会显示错误
  }
}

function reload() {
  void list.load()
  void refreshSummary()
}

function openDetail(row: InboundMail) {
  currentId.value = row.id
  detailVisible.value = true
}

onMounted(() => { if (canView.value) reload() })
</script>

<template>
  <section class="outreach-page erp-glass-list">
    <el-empty v-if="!canView" description="当前账号无权查看收到的邮件" :image-size="72" />
    <template v-else>
      <section class="erp-list-filter">
        <header class="page-heading erp-list-heading">
          <div>
            <h1>收到的邮件 <el-tag v-if="unhandled" type="danger" round size="small">{{ unhandled }} 封待处理</el-tag></h1>
          </div>
        </header>
        <section class="filter-panel erp-list-filters">
          <el-input v-model="filters.q" :prefix-icon="Search" clearable placeholder="搜索发件人 / 主题 / 公司 / 联系人" @keyup.enter="list.search" />
          <el-select v-model="filters.category" clearable placeholder="分类：全部"><el-option v-for="item in categories" :key="item.value" :label="item.label" :value="item.value" /></el-select>
          <el-tag v-if="filters.ai_label" closable @close="filters.ai_label = ''; list.search()">有兴趣 / 提问</el-tag>
          <el-select v-model="filters.handled" placeholder="处理状态">
            <el-option label="待处理" value="false" /><el-option label="已处理" value="true" /><el-option label="全部" value="all" />
          </el-select>
          <div class="erp-list-filter-actions"><el-button class="erp-button-motion" @click="list.reset">重置</el-button><el-button class="erp-button-motion" type="primary" @click="list.search">查询</el-button></div>
        </section>
      </section>

      <el-alert v-if="errorMessage" :title="errorMessage" type="error" show-icon :closable="false"><template #default><el-button link type="primary" @click="list.load">重试</el-button></template></el-alert>

      <section class="table-card erp-list-data">
        <div class="table-toolbar erp-list-toolbar"><span>共 {{ total }} 封</span><el-button class="erp-button-motion" :icon="Refresh" :loading="loading" @click="reload">刷新</el-button></div>
        <div class="erp-list-table-frame">
          <el-table v-loading="loading" height="100%" :data="rows" row-key="id" :empty-text="filters.handled === 'false' ? '没有待处理的邮件' : '还没有收到邮件'">
            <el-table-column label="收到时间" width="150"><template #default="{ row }">{{ outreachDate(row.received_at) }}</template></el-table-column>
            <el-table-column label="分类" width="110"><template #default="{ row }"><span :class="['erp-list-tag', `erp-list-tag--${inboundCategoryTone[row.category] || 'neutral'}`]">{{ row.category_label }}</span></template></el-table-column>
            <el-table-column label="发件人" min-width="200" show-overflow-tooltip><template #default="{ row }"><button class="code-link" @click="openDetail(row)">{{ row.from_name || row.from_address }}</button><div v-if="row.from_name" class="sub">{{ row.from_address }}</div></template></el-table-column>
            <el-table-column label="主题" min-width="240" show-overflow-tooltip><template #default="{ row }">{{ row.subject || '（无主题）' }}<div v-if="row.ai_summary_zh" class="sub">{{ row.ai_summary_zh }}</div></template></el-table-column>
            <el-table-column label="线索公司 / 联系人" min-width="200" show-overflow-tooltip><template #default="{ row }"><template v-if="row.company_name">{{ row.company_name }}<div class="sub">{{ row.contact_name }}</div></template><span v-else class="sub">对不上</span></template></el-table-column>
            <el-table-column label="系统处理" min-width="220" show-overflow-tooltip><template #default="{ row }">{{ row.action_taken || '—' }}</template></el-table-column>
            <el-table-column label="负责人" width="110" show-overflow-tooltip><template #default="{ row }">{{ row.owner_name || '—' }}</template></el-table-column>
            <el-table-column label="状态" width="80"><template #default="{ row }"><span :class="['erp-list-tag', row.handled ? 'erp-list-tag--neutral' : 'erp-list-tag--warning']">{{ row.handled ? '已处理' : '待处理' }}</span></template></el-table-column>
            <el-table-column label="操作" width="70" fixed="right"><template #default="{ row }"><el-button link @click="openDetail(row)">查看</el-button></template></el-table-column>
          </el-table>
        </div>
        <footer class="erp-list-footer">
          <el-pagination v-if="total" v-model:current-page="page" v-model:page-size="pageSize" :page-sizes="[20, 50, 100]" :total="total" layout="total, sizes, prev, pager, next" @change="list.load" />
        </footer>
      </section>

      <InboundDetailDialog v-model="detailVisible" :link-id="currentId" :categories="categories" @changed="reload" />
    </template>
  </section>
</template>

<style scoped lang="scss">
.outreach-page.erp-glass-list {
  .page-heading h1 { display: flex; align-items: center; gap: 8px; }
  .filter-panel > :deep(.el-input) { width: 286px; }
  .filter-panel > :deep(.el-select) { width: 140px; }
  .table-toolbar { justify-content: space-between; font-size: 12px; }
  .code-link { padding: 0; border: 0; color: var(--erp-table-text); background: none; cursor: pointer; font: inherit; font-weight: 600; text-align: left; }
  .code-link:hover { text-decoration: underline; }
  .sub { overflow: hidden; font-size: 12px; color: var(--erp-color-text-secondary); text-overflow: ellipsis; white-space: nowrap; }
}
</style>
