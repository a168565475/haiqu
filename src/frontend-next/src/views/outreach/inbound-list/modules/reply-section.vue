<script setup lang="ts">
import { computed } from 'vue';
import { formatDateTime } from '@/utils/format';
import StatusTag from '@/components/list/status-tag.vue';
import type { StatusTone } from '@/components/list/status-tone';
import type { InboundMailDetail } from '@/types/outreach';

/** 回信：没回过时可以让 AI 起草再修改；回过就只读 */
const props = defineProps<{
  detail: InboundMailDetail;
  canChange: boolean;
  drafting: boolean;
  sending: boolean;
}>();
const subject = defineModel<string>('subject', { required: true });
const body = defineModel<string>('body', { required: true });
const emit = defineEmits<{ draft: []; send: []; copy: [] }>();

const sentTag = computed(() => {
  const sent = props.detail.reply_sent;
  if (!sent) return null;
  const time = sent.sent_at ? ` · ${formatDateTime(sent.sent_at)}` : '';
  let tone: StatusTone = 'active';
  if (sent.status === 'SENT') tone = 'done';
  else if (sent.error) tone = 'danger';
  return { label: `${sent.status_label}${time}`, tone };
});
</script>

<template>
  <section class="flex-col gap-8px" data-testid="reply-section">
    <div class="min-h-32px flex-y-center gap-8px">
      <h3 class="font-600">回信</h3>
      <StatusTag v-if="sentTag" v-bind="sentTag" />
      <ElButton v-if="canChange && !detail.reply_sent" class="ml-auto" :loading="drafting" @click="emit('draft')">
        {{ body ? '重新写' : 'AI 写回信' }}
      </ElButton>
    </div>
    <template v-if="detail.reply_sent">
      <p v-if="detail.reply_sent.error" class="text-danger">{{ detail.reply_sent.error }}</p>
      <div class="sent-reply">
        <strong class="mb-8px block font-600">{{ detail.reply_subject }}</strong>
        <pre>{{ detail.reply_body }}</pre>
      </div>
    </template>
    <template v-else-if="body || drafting">
      <ElAlert v-if="detail.reply_check_zh.length" type="warning" :closable="false" title="发送前请核对">
        <ul class="list-disc pl-16px">
          <li
            v-for="item in detail.reply_check_zh"
            :key="item"
            :class="{ 'text-danger font-600': item.startsWith('要改：') }"
          >
            {{ item }}
          </li>
        </ul>
      </ElAlert>
      <ElInput v-model="subject" maxlength="250" aria-label="回信主题" />
      <ElInput
        v-model="body"
        type="textarea"
        aria-label="回信正文"
        :autosize="{ minRows: 8, maxRows: 24 }"
        :disabled="drafting"
      />
      <div class="flex justify-end gap-8px">
        <ElButton @click="emit('copy')">复制</ElButton>
        <ElTooltip :disabled="detail.can_reply" :content="`${detail.mailbox_address} 没有打开发信`" placement="top">
          <span>
            <ElButton
              type="primary"
              data-testid="send-reply"
              :disabled="!detail.can_reply || !body.trim() || drafting"
              :loading="sending"
              @click="emit('send')"
            >
              发送
            </ElButton>
          </span>
        </ElTooltip>
      </div>
    </template>
  </section>
</template>

<style scoped lang="scss">
.sent-reply {
  max-height: 340px;
  padding: 12px;
  overflow: auto;
  border-radius: var(--erp-radius-control);
  background: var(--erp-color-subtle);

  pre {
    margin: 0;
    font: inherit;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }
}
</style>
