<script setup lang="ts">
import { computed } from 'vue';
import { formatDateTime } from '@/utils/format';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import StatusTag from '@/components/list/status-tag.vue';
import FactList from '@/components/page/fact-list.vue';
import type { OutboundMessageDetail } from '@/types/outreach';
import { outboundTone } from '../outbound-status';

const props = defineProps<{
  detail: OutboundMessageDetail | null;
  loading: boolean;
  canCancel: boolean;
  cancelling: boolean;
  error: string;
}>();
const visible = defineModel<boolean>({ required: true });
const emit = defineEmits<{ cancel: [] }>();

const facts = computed(() => {
  const { detail } = props;
  if (!detail) return [];
  const viaChangyou = detail.channel === 'CHANGYOU';
  return [
    [
      { label: '收件人', value: detail.to_address },
      { label: '发件人', value: `${detail.from_name} <${detail.from_address}>` },
      { label: '回复到', value: detail.reply_to },
      ...(viaChangyou ? [{ label: '畅邮回执', value: detail.provider_text }] : [])
    ],
    [
      { label: '收件人国家', value: detail.recipient_country || '未知（按默认时区）' },
      { label: '计划时间', value: formatDateTime(detail.scheduled_at) },
      { label: '发送时间', value: formatDateTime(detail.sent_at) },
      ...(viaChangyou ? [{ label: '畅邮任务编号', value: detail.provider_id }] : [])
    ]
  ];
});
</script>

<template>
  <AppWindowDialog v-model="visible" :title="detail?.subject || '邮件详情'" :width="760">
    <div v-loading="loading" class="min-h-120px flex-col gap-16px" data-testid="outbound-detail">
      <template v-if="detail">
        <div class="flex-y-center gap-12px">
          <StatusTag :label="detail.status_label" :tone="outboundTone(detail.status)" />
          <span class="text-secondary">尝试 {{ detail.attempt_count }} 次</span>
        </div>
        <ElAlert v-if="detail.error_text" type="warning" show-icon :closable="false" :title="detail.error_text" />
        <div class="grid grid-cols-2 gap-x-24px">
          <FactList v-for="(group, index) in facts" :key="index" :facts="group" :label-width="84" />
        </div>
        <section>
          <h3 class="mb-8px font-600">正文</h3>
          <pre class="mail-body">{{ detail.text_body }}</pre>
        </section>
      </template>
    </div>
    <template #footer>
      <div class="flex-col gap-8px">
        <ElAlert v-if="error" type="error" show-icon :closable="false" :title="error" />
        <div class="flex justify-end gap-8px">
          <ElButton
            v-if="canCancel && detail?.status === 'QUEUED'"
            type="danger"
            plain
            :loading="cancelling"
            @click="emit('cancel')"
          >
            取消发送
          </ElButton>
          <ElButton @click="visible = false">关闭</ElButton>
        </div>
      </div>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.mail-body {
  max-height: 340px;
  margin: 0;
  padding: 12px;
  overflow: auto;
  border-radius: var(--erp-radius-control);
  background: var(--erp-color-subtle);
  font: inherit;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
</style>
