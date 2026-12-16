<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { Refresh, Search } from '@element-plus/icons-vue'

import AppWindowDialog from '@/components/common/AppWindowDialog.vue'
import {
  cancelOutboundMessage, fetchOutboundMessage, fetchOutboundMessages, fetchOutboundOptions, outreachDate, outreachErrorMessage,
} from '@/api/outreach'
import { useOutreachList } from '@/composables/useOutreachList'
import { useAuthStore } from '@/stores/auth'
import type { OutboundMessage, OutboundMessageDetail, OutreachChoice } from '@/types/outreach'

const authStore = useAuthStore()
const canView = computed(() => authStore.hasPermission('mailer.view_outboundmessage'))
const canCancel = computed(() => authStore.hasPermission('mailer.change_outboundmessage'))
const list = useOutreachList(fetchOutboundMessages, { q: '', status: '', owner: '' })
list.applyQuery(useRoute().query)
const { rows, total, page, pageSize, loading, errorMessage, filters } = list
const statuses = ref<OutreachChoice[]>([])
const owners = ref<OutreachChoice[]>([])

const detailVisible = ref(false)
const detailLoading = ref(false)
const detail = ref<OutboundMessageDetail | null>(null)
const detailEtag = ref<string | null>(null)
const cancelling = ref(false)

const statusTone: Record<string, string> = {
  QUEUED: 'info', SENDING: 'info', SENT: 'success', FAILED: 'danger', BLOCKED: 'warning', CANCELLED: 'neutral',
}

async function openDetail(row: OutboundMessage) {
  detailVisible.value = true
  detailLoading.value = true
  detail.value = null
  try {
    const result = await fetchOutboundMessage(row.id)
    detail.value = result.data
    detailEtag.value = result.etag
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
    detailVisible.value = false
  } finally {
    detailLoading.value = false
  }
}

async function cancelCurrent() {
  if (!detail.value || !detailEtag.value) return
  try {
    await ElMessageBox.confirm(`取消发给 ${detail.value.to_address} 的这封信？取消后不会再发送。`, '取消发送', {
      confirmButtonText: '取消发送', cancelButtonText: '再想想', type: 'warning',
    })
  } catch {
    return
  }
  cancelling.value = true
  try {
    const result = await cancelOutboundMessage(detail.value.id, detailEtag.value)
    detail.value = result.data
    detailEtag.value = result.etag
    ElMessage.success('已取消')
    void list.load()
  } catch (error) {
    ElMessage.error(outreachErrorMessage(error))
  } finally {
    cancelling.value = false
  }
}

onMounted(async () => {
  if (!canView.value) return
  await Promise.all([
    fetchOutboundOptions().then(value => { statuses.value = value.statuses; owners.value = value.owners }).catch(() => undefined),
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
          <div><h1>发送记录</h1></div>
        </header>
        <section class="filter-panel erp-list-filters">
          <el-input v-model="filters.q" :prefix-icon="Search" clearable placeholder="搜索收件人 / 主题" @keyup.enter="list.search" />
          <el-select v-if="owners.length" v-model="filters.owner" clearable filterable placeholder="业务员：全部"><el-option v-for="item in owners" :key="item.value" :label="item.label" :value="item.value" /></el-select>
          <el-select v-model="filters.status" clearable placeholder="状态：全部"><el-option v-for="item in statuses" :key="item.value" :label="item.label" :value="item.value" /></el-select>
          <div class="erp-list-filter-actions"><el-button class="erp-button-motion" @click="list.reset">重置</el-button><el-button class="erp-button-motion" type="primary" @click="list.search">查询</el-button></div>
        </section>
      </section>

      <el-alert v-if="errorMessage" :title="errorMessage" type="error" show-icon :closable="false"><template #default><el-button link type="primary" @click="list.load">重试</el-button></template></el-alert>

      <section class="table-card erp-list-data">
        <div class="table-toolbar erp-list-toolbar"><span>共 {{ total }} 封</span><el-button class="erp-button-motion" :icon="Refresh" :loading="loading" @click="list.load">刷新</el-button></div>
        <div class="erp-list-table-frame">
          <el-table v-loading="loading" height="100%" :data="rows" row-key="id" empty-text="还没有发出过邮件">
            <el-table-column label="收件人" min-width="200" show-overflow-tooltip><template #default="{ row }"><button class="code-link" @click="openDetail(row)">{{ row.to_address }}</button></template></el-table-column>
            <el-table-column label="主题" min-width="200" prop="subject" show-overflow-tooltip />
            <el-table-column v-if="owners.length" label="业务员" min-width="100" show-overflow-tooltip><template #default="{ row }">{{ row.owner_name || '—' }}</template></el-table-column>
            <el-table-column label="发件地址" min-width="180" prop="from_address" show-overflow-tooltip />
            <el-table-column label="状态" width="100"><template #default="{ row }"><span :class="['erp-list-tag', `erp-list-tag--${statusTone[row.status] || 'neutral'}`]">{{ row.status_label }}</span></template></el-table-column>
            <el-table-column label="畅邮回执" min-width="130" show-overflow-tooltip><template #default="{ row }">{{ row.provider_text || '—' }}</template></el-table-column>
            <el-table-column label="计划 / 发送时间" min-width="170"><template #default="{ row }">{{ outreachDate(row.sent_at || row.scheduled_at || row.created_at) }}</template></el-table-column>
            <el-table-column label="打开" width="120">
              <template #default="{ row }">
                <el-tooltip v-if="row.opened_at" :content="`第一次 ${outreachDate(row.opened_at)}，共 ${row.open_count} 次`" placement="top">
                  <span class="opened">已打开 {{ row.open_count }}</span>
                </el-tooltip>
                <span v-else-if="row.open_tracked" class="muted-cell">未打开</span>
                <span v-else class="muted-cell">—</span>
              </template>
            </el-table-column>
            <el-table-column label="原因" min-width="150" show-overflow-tooltip><template #default="{ row }">{{ row.error_text || '—' }}</template></el-table-column>
            <el-table-column label="操作" width="80" fixed="right"><template #default="{ row }"><el-button link @click="openDetail(row)">详情</el-button></template></el-table-column>
          </el-table>
        </div>
        <footer class="erp-list-footer">
          <el-pagination v-if="total" v-model:current-page="page" v-model:page-size="pageSize" :page-sizes="[20, 50, 100]" :total="total" layout="total, sizes, prev, pager, next" @change="list.load" />
        </footer>
      </section>

      <AppWindowDialog v-model="detailVisible" :title="detail?.subject || '邮件详情'" :width="720">
        <div v-loading="detailLoading">
          <template v-if="detail">
            <el-descriptions :column="2" border>
              <el-descriptions-item label="状态">{{ detail.status_label }}</el-descriptions-item>
              <el-descriptions-item label="尝试次数">{{ detail.attempt_count }}</el-descriptions-item>
              <el-descriptions-item label="发件人">{{ detail.from_name }} &lt;{{ detail.from_address }}&gt;</el-descriptions-item>
              <el-descriptions-item label="回复到">{{ detail.reply_to || '—' }}</el-descriptions-item>
              <el-descriptions-item label="收件人">{{ detail.to_address }}</el-descriptions-item>
              <el-descriptions-item label="收件人国家">{{ detail.recipient_country || '未知（按默认时区）' }}</el-descriptions-item>
              <el-descriptions-item label="计划时间">{{ outreachDate(detail.scheduled_at) }}</el-descriptions-item>
              <el-descriptions-item label="发送时间">{{ outreachDate(detail.sent_at) }}</el-descriptions-item>
              <el-descriptions-item v-if="detail.channel === 'CHANGYOU'" label="畅邮回执">{{ detail.provider_text }}</el-descriptions-item>
              <el-descriptions-item v-if="detail.channel === 'CHANGYOU'" label="畅邮任务编号">{{ detail.provider_id || '—' }}</el-descriptions-item>
              <el-descriptions-item v-if="detail.error_text" label="原因" :span="2">{{ detail.error_text }}</el-descriptions-item>
            </el-descriptions>
            <h3 class="section-title">正文</h3>
            <pre class="mail-body">{{ detail.text_body }}</pre>
          </template>
        </div>
        <template #footer>
          <el-button v-if="canCancel && detail?.status === 'QUEUED'" type="danger" plain :loading="cancelling" @click="cancelCurrent">取消发送</el-button>
          <el-button @click="detailVisible = false">关闭</el-button>
        </template>
      </AppWindowDialog>
    </template>
  </section>
</template>

<style scoped lang="scss">
.outreach-page.erp-glass-list {
  .filter-panel > :deep(.el-input) { width: 286px; }
  .filter-panel > :deep(.el-select) { width: 150px; }
  .table-toolbar { justify-content: space-between; font-size: 12px; }
  .code-link { padding: 0; border: 0; color: var(--erp-table-text); background: none; cursor: pointer; font: inherit; font-weight: 600; text-align: left; }
  .code-link:hover { text-decoration: underline; }
}
.section-title { margin: 20px 0 10px; font-size: 15px; }
.mail-body { max-height: 320px; overflow: auto; margin: 0; padding: 12px; white-space: pre-wrap; word-break: break-word; font: inherit; color: var(--el-text-color-primary); font-size: 13px; background: var(--erp-table-header-background); border-radius: var(--erp-radius-control); }
.opened { color: #2b8a3e; font-weight: 600; }
.muted-cell { color: var(--erp-color-text-muted); }
</style>
