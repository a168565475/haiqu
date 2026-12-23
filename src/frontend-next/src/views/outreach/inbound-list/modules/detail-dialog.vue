<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import { formatDateTime } from '@/utils/format';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import StatusTag from '@/components/list/status-tag.vue';
import FactList from '@/components/page/fact-list.vue';
import type { InboundMailDetail, OutreachChoice } from '@/types/outreach';
import { classifiedByLabel } from '../../inboundDisplay';
import { inboundTone } from '../inbound-tone';
import { useInboundDetail } from '../use-inbound-detail';
import ReplySection from './reply-section.vue';

/** 一封收到的邮件：收到的邮件列表、开发信审核页共用 */
const props = defineProps<{ linkId: string | null; categories: OutreachChoice[] }>();
const visible = defineModel<boolean>({ required: true });
const emit = defineEmits<{ changed: [] }>();

const router = useRouter();
const {
  canChange,
  canAssist,
  loading,
  busy,
  actionError,
  detail,
  newCategory,
  options,
  toggleHandled,
  reclassify,
  reply,
  drafting,
  sending,
  draftReply,
  sendReply,
  copyReply
} = useInboundDetail({
  visible,
  linkId: () => props.linkId,
  categories: () => props.categories,
  changed: () => emit('changed')
});

const showReply = computed(
  () => detail.value?.category === 'REPLY' && (canChange.value || Boolean(detail.value.reply_sent))
);

function handledText(mail: InboundMailDetail) {
  if (!mail.handled) return '待处理';
  return mail.handled_by_name ? `已处理（${mail.handled_by_name}）` : '已处理（自动）';
}

function contactText(mail: InboundMailDetail) {
  const name = mail.contact_name || '对不上';
  return mail.counterpart_email ? `${name}（${mail.counterpart_email}）` : name;
}

const facts = computed(() => {
  const mail = detail.value;
  if (!mail) return { left: [], right: [], wide: [] };
  const bounce = `${mail.bounce_status} ${mail.bounce_diagnostic}`.trim();
  return {
    left: [
      { label: '发件人', value: `${mail.from_name} <${mail.from_address}>`.trim() },
      { label: '客户', value: mail.company_name || '对不上' },
      { label: '联系人', value: contactText(mail) }
    ],
    right: [
      { label: '收件邮箱', value: mail.mailbox_address },
      { label: '收到时间', value: formatDateTime(mail.received_at) },
      { label: '负责人', value: mail.owner_name }
    ],
    wide: [
      {
        label: '回的是哪封',
        value: mail.outbound_subject
          ? `${mail.outbound_subject}（${formatDateTime(mail.outbound_sent_at)} 发出）`
          : '对不上我们发的信'
      },
      ...(bounce ? [{ label: '退信原因', value: bounce }] : []),
      { label: '系统处理', value: mail.action_taken || '没有自动处理' },
      ...(mail.attachment_names.length
        ? [{ label: '附件', value: `${mail.attachment_names.join('、')}（未保存）` }]
        : [])
    ]
  };
});

function askAssistant() {
  router.push({ name: 'outreach-assistant', query: { inbound: props.linkId } });
}
</script>

<template>
  <!-- 正在写的回信只在这个窗口里，点到窗口外面不能关掉 -->
  <AppWindowDialog
    v-model="visible"
    :title="detail?.subject || '收到的邮件'"
    :width="960"
    :close-on-click-modal="false"
  >
    <div v-loading="loading" class="min-h-160px flex-col gap-16px" data-testid="inbound-detail">
      <template v-if="detail">
        <div class="flex-y-center flex-wrap gap-8px">
          <StatusTag :label="detail.category_label" :tone="inboundTone(detail.category)" />
          <StatusTag :label="handledText(detail)" :tone="detail.handled ? 'neutral' : 'waiting'" />
          <span class="text-secondary">
            {{ classifiedByLabel[detail.classified_by] || '—' }}分类：{{ detail.classify_reason || '—' }}
          </span>
        </div>
        <div class="flex-col gap-8px">
          <div class="grid grid-cols-2 gap-x-24px">
            <FactList :facts="facts.left" />
            <FactList :facts="facts.right" />
          </div>
          <FactList :facts="facts.wide" />
        </div>
        <section v-if="detail.ai_summary_zh" class="ai-summary">
          <strong class="font-600">AI 摘要</strong>
          <span v-if="detail.ai_label_text" class="ml-8px text-secondary">{{ detail.ai_label_text }}</span>
          <p>{{ detail.ai_summary_zh }}</p>
        </section>
        <section>
          <h3 class="mb-8px font-600">正文</h3>
          <pre class="mail-body">{{ detail.text_body || '（没有文字内容）' }}</pre>
        </section>
        <ReplySection
          v-if="showReply"
          v-model:subject="reply.subject"
          v-model:body="reply.body"
          :detail="detail"
          :can-change="canChange"
          :drafting="drafting"
          :sending="sending"
          @draft="draftReply"
          @send="sendReply"
          @copy="copyReply"
        />
      </template>
    </div>
    <template #footer>
      <div class="flex-col gap-8px">
        <ElAlert v-if="actionError" type="error" show-icon :closable="false" :title="actionError" />
        <div class="flex-y-center flex-wrap gap-8px">
          <template v-if="canChange && detail">
            <ElSelect v-model="newCategory" class="w-144px!" aria-label="改分类" placeholder="改分类为…" clearable>
              <ElOption v-for="item in options" :key="item.value" :label="item.label" :value="item.value" />
            </ElSelect>
            <ElButton :disabled="!newCategory" :loading="busy" @click="reclassify">改分类</ElButton>
          </template>
          <div class="ml-auto flex gap-8px">
            <ElButton v-if="canAssist && detail && linkId" @click="askAssistant">回复建议</ElButton>
            <ElButton
              v-if="canChange && detail"
              data-testid="toggle-handled"
              :type="detail.handled ? undefined : 'primary'"
              :loading="busy"
              @click="toggleHandled"
            >
              {{ detail.handled ? '改回待处理' : '标为处理完' }}
            </ElButton>
            <ElButton @click="visible = false">关闭</ElButton>
          </div>
        </div>
      </div>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.ai-summary {
  padding: 10px 12px;
  border-radius: var(--erp-radius-control);
  background: var(--erp-color-info-soft);
}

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
