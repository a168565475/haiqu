<script setup lang="ts">
import type { NotificationRule } from '@/types/notifications';
import { placeholder } from '../rule-text';
import type { RuleEditor } from '../use-rule-editor';

const { editor } = defineProps<{ editor: RuleEditor; roleNames: (rule: NotificationRule) => string }>();
const { preview, previewExpired, previewing, busy, selected, requiredDefinitions, optionalDefinitions } = editor;
const { recipients, recipientSearch, recipientLoading, bindingId, sending, checking, sendStarted, sendError } = editor;
const { attempt, canSend, awaitingOutcome, sendReady, previewRule, loadRecipients, sendPreview, checkAttempt } = editor;

const variableGroups = [
  { title: '必要变量', label: '必要变量', items: requiredDefinitions, empty: '暂无必要变量说明。' },
  { title: '可用变量（非必填）', label: '可用变量', items: optionalDefinitions, empty: '无其他可用变量。' }
];
</script>

<template>
  <aside class="preview">
    <section
      v-for="group in variableGroups"
      :key="group.label"
      class="variable-group mb-12px"
      :aria-label="group.label"
    >
      <h3 class="mb-4px text-13px font-600">{{ group.title }}</h3>
      <div class="flex flex-wrap gap-6px">
        <span v-for="item in group.items.value" :key="item.name" class="variable">
          {{ item.label }}
          <code>{{ placeholder(item.name) }}</code>
        </span>
      </div>
      <p v-if="!group.items.value.length" class="hint">{{ group.empty }}</p>
    </section>

    <div class="mb-8px flex-y-center gap-8px">
      <strong class="mr-auto font-600">预览</strong>
      <ElButton size="small" :loading="previewing" :disabled="busy || awaitingOutcome" @click="previewRule">
        生成预览
      </ElButton>
    </div>
    <template v-if="preview && selected">
      <p class="mb-6px">
        {{ preview.scope_label }} ·
        {{ roleNames({ ...selected, recipient_role_codes: preview.recipient_role_codes }) }}
      </p>
      <div
        v-if="preview.message_type === 'template_card' && preview.template_card"
        class="preview-message template-card"
        aria-label="企业微信模板卡片预览"
      >
        <p class="hint">{{ preview.template_card.source.desc }}</p>
        <strong class="font-600">{{ preview.template_card.main_title.title }}</strong>
        <p class="hint">{{ preview.template_card.main_title.desc }}</p>
        <p>{{ preview.template_card.sub_title_text }}</p>
        <div class="template-card-footer">
          <span>{{ preview.template_card.jump_list[0]?.title }}</span>
          <span aria-hidden="true">›</span>
        </div>
      </div>
      <div v-else class="preview-message">
        <strong class="font-600">{{ preview.title }}</strong>
        <p>{{ preview.body }}</p>
      </div>
      <p v-if="preview.send_blocked_reason" class="mt-6px text-danger" role="alert">
        {{ preview.send_blocked_reason }}
      </p>
      <p v-if="previewExpired" class="hint" role="status">预览已过期，请重新生成。</p>
      <p v-for="warning in preview.warnings" :key="warning" class="hint">{{ warning }}</p>
      <p v-if="preview.recipient_note" class="hint">{{ preview.recipient_note }}</p>
    </template>
    <p v-else class="preview-empty">点击生成预览；修改规则后需重新生成。</p>
    <p class="hint">
      预览使用示例内容，不会发送消息；没有真实单据详情，“查看详情”进入ERP首页。点“发送预览”才会发给下方选定的一人。
    </p>

    <section class="mt-12px" aria-label="发送预览">
      <label class="mb-4px block" for="notification-preview-recipient">发给哪位已绑定员工</label>
      <div class="flex flex-wrap gap-8px">
        <ElSelect
          id="notification-preview-recipient"
          v-model="bindingId"
          class="w-200px!"
          :disabled="!canSend || busy || !recipients?.available || sendStarted"
          :loading="recipientLoading"
          filterable
          remote
          :remote-method="loadRecipients"
          placeholder="选择或搜索员工姓名"
        >
          <ElOption
            v-for="person in recipients?.data"
            :key="person.binding_id"
            :value="person.binding_id"
            :label="person.employee_name"
          />
        </ElSelect>
        <ElButton type="primary" :loading="sending" :disabled="!sendReady" @click="sendPreview">发送预览</ElButton>
        <ElButton
          v-if="sendStarted"
          class="ml-0!"
          :loading="checking"
          :disabled="sending || !canSend"
          @click="checkAttempt"
        >
          查询本次结果
        </ElButton>
        <ElButton
          v-if="canSend && !recipients && !recipientLoading"
          class="ml-0!"
          :disabled="busy"
          @click="loadRecipients()"
        >
          重新读取接收人员
        </ElButton>
        <ElButton
          v-if="recipients && recipients.data.length < recipients.count"
          class="ml-0!"
          :disabled="recipientLoading || busy"
          @click="loadRecipients(recipientSearch, true)"
        >
          加载更多人员
        </ElButton>
      </div>
      <p v-if="!canSend" class="hint">试发需要通知规则和企业微信两项管理权限。</p>
      <p v-else-if="recipients?.message" class="hint" role="status">{{ recipients.message }}</p>
      <p v-if="attempt" class="hint" role="status">{{ attempt.recipient_name }}：{{ attempt.message }}</p>
      <p v-if="sendError" class="mt-6px text-danger" role="alert">{{ sendError }}</p>
    </section>
  </aside>
</template>

<style scoped lang="scss">
.hint {
  margin-top: 4px;
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  line-height: 18px;
}

.variable {
  padding: 2px 8px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-control);
  font-size: 12px;
  line-height: 18px;

  code {
    color: var(--erp-color-text-secondary);
  }
}

.preview-empty {
  padding: 12px 16px;
  border: 1px dashed var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  color: var(--erp-color-text-secondary);
}

.preview-message {
  padding: 12px 16px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-subtle);
  line-height: 22px;
  overflow-wrap: anywhere;
  white-space: pre-line;
}

.template-card-footer {
  display: flex;
  justify-content: space-between;
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px solid var(--erp-color-border);
}
</style>
