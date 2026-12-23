<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { fetchInboundMails, fetchInboundSummary, outreachErrorMessage } from '@/api/outreach';
import { formatDateTime } from '@/utils/format';
import StatusTag from '@/components/list/status-tag.vue';
import { useAuthStore } from '@/stores/auth';
import type { InboundMail, OutreachChoice } from '@/types/outreach';
import { inboundTone } from '../inbound-tone';
import DetailDialog from './detail-dialog.vue';

/** 某个联系人（或某家公司）收到的邮件，嵌在别的页面里 */
const props = defineProps<{ contactId?: string | null; companyId?: string | null }>();

const auth = useAuthStore();
const canView = computed(() => auth.hasPermission('outreach.view_inboundlink'));
const rows = ref<InboundMail[]>([]);
const loading = ref(false);
const errorMessage = ref('');
const categories = ref<OutreachChoice[]>([]);
const detailVisible = ref(false);
const currentId = ref<string | null>(null);
let latest = 0;

async function load() {
  if (!canView.value || (!props.contactId && !props.companyId)) return;
  latest += 1;
  const request = latest;
  loading.value = true;
  errorMessage.value = '';
  const owner = props.contactId ? { contact_id: props.contactId } : { company_id: props.companyId || '' };
  try {
    const [page, summary] = await Promise.all([
      fetchInboundMails({ page: 1, page_size: 50, handled: 'all', ...owner }),
      categories.value.length ? null : fetchInboundSummary()
    ]);
    if (request !== latest) return;
    rows.value = page.data;
    if (summary) categories.value = summary.categories;
  } catch (error) {
    if (request === latest) errorMessage.value = outreachErrorMessage(error);
  } finally {
    if (request === latest) loading.value = false;
  }
}

function openDetail(row: InboundMail) {
  currentId.value = row.id;
  detailVisible.value = true;
}

watch(() => [props.contactId, props.companyId], load, { immediate: true });
</script>

<template>
  <div v-if="canView" v-loading="loading" class="min-h-32px">
    <p v-if="errorMessage" class="text-danger">{{ errorMessage }}</p>
    <p v-else-if="!rows.length" class="text-secondary">还没有收到对方的邮件</p>
    <ul v-else class="flex-col gap-10px">
      <li v-for="row in rows" :key="row.id">
        <div class="flex-y-center flex-wrap gap-8px">
          <StatusTag :label="row.category_label" :tone="inboundTone(row.category)" />
          <StatusTag v-if="!row.handled" label="待处理" tone="waiting" />
          <span class="text-12px text-secondary">{{ formatDateTime(row.received_at) }}</span>
        </div>
        <button type="button" class="mail-link" @click="openDetail(row)">{{ row.subject || '（无主题）' }}</button>
        <p v-if="row.ai_summary_zh" class="text-12px text-secondary">{{ row.ai_summary_zh }}</p>
      </li>
    </ul>
    <DetailDialog v-model="detailVisible" :link-id="currentId" :categories="categories" @changed="load" />
  </div>
</template>

<style scoped lang="scss">
.mail-link {
  padding: 0;
  border: 0;
  color: var(--erp-color-selected-text);
  background: none;
  font: inherit;
  text-align: left;
  cursor: pointer;

  &:hover {
    text-decoration: underline;
  }
}
</style>
