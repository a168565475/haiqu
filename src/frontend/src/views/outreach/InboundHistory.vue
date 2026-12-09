<script setup lang="ts">
import { ref, watch } from 'vue'

import { fetchInboundMails, fetchInboundSummary, outreachDate, outreachErrorMessage } from '@/api/outreach'
import { useAuthStore } from '@/stores/auth'
import type { InboundMail, OutreachChoice } from '@/types/outreach'

import InboundDetailDialog from './InboundDetailDialog.vue'
import { inboundCategoryTone } from './inboundDisplay'

/** 某个联系人（或某家线索公司）收到的邮件：审核页和线索公司弹窗里用。 */
const props = defineProps<{ contactId?: string | null; companyId?: string | null }>()
const authStore = useAuthStore()
const rows = ref<InboundMail[]>([])
const loading = ref(false)
const errorMessage = ref('')
const categories = ref<OutreachChoice[]>([])
const detailVisible = ref(false)
const currentId = ref<string | null>(null)

async function load() {
  if (!authStore.hasPermission('outreach.view_inboundlink') || (!props.contactId && !props.companyId)) return
  loading.value = true
  errorMessage.value = ''
  try {
    const params = { page: 1, page_size: 50, handled: 'all', ...(props.contactId ? { contact_id: props.contactId } : { company_id: props.companyId || '' }) }
    const [page, summary] = await Promise.all([fetchInboundMails(params), categories.value.length ? null : fetchInboundSummary()])
    rows.value = page.data
    if (summary) categories.value = summary.categories
  } catch (error) {
    errorMessage.value = outreachErrorMessage(error)
  } finally {
    loading.value = false
  }
}

watch(() => [props.contactId, props.companyId], load, { immediate: true })
</script>

<template>
  <div v-if="authStore.hasPermission('outreach.view_inboundlink')" v-loading="loading" class="inbound-history">
    <p v-if="errorMessage" class="error">{{ errorMessage }}</p>
    <p v-else-if="!rows.length" class="empty">还没有收到对方的邮件</p>
    <ul v-else>
      <li v-for="row in rows" :key="row.id">
        <span :class="['erp-list-tag', `erp-list-tag--${inboundCategoryTone[row.category] || 'neutral'}`]">{{ row.category_label }}</span>
        <button class="link" @click="currentId = row.id; detailVisible = true">{{ row.subject || '（无主题）' }}</button>
        <span class="meta">{{ outreachDate(row.received_at) }}<template v-if="!row.handled"> · <b>待处理</b></template></span>
        <p v-if="row.ai_summary_zh" class="summary">{{ row.ai_summary_zh }}</p>
      </li>
    </ul>
    <InboundDetailDialog v-model="detailVisible" :link-id="currentId" :categories="categories" @changed="load" />
  </div>
</template>

<style scoped lang="scss">
.inbound-history { min-height: 32px; font-size: 13px; }
.inbound-history ul { display: flex; flex-direction: column; gap: 8px; margin: 0; padding: 0; list-style: none; }
.inbound-history li { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.link { padding: 0; border: 0; color: var(--el-color-primary); background: none; cursor: pointer; font: inherit; text-align: left; }
.link:hover { text-decoration: underline; }
.meta, .empty { margin: 0; font-size: 12px; color: var(--erp-color-text-secondary); }
.meta b { color: var(--el-color-warning); }
.summary { flex-basis: 100%; margin: 0 0 0 4px; font-size: 12px; color: var(--erp-color-text-secondary); }
.error { margin: 0; color: var(--el-color-danger); }
</style>
