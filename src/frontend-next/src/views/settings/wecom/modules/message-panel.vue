<script setup lang="ts">
import { nextTick, ref } from 'vue';
import type { InputInstance } from 'element-plus';
import PagePanel from '@/components/page/page-panel.vue';
import { MAX_BYTES, messageVariables } from '../message-text';
import type { MessageVariable } from '../message-text';
import { useMessagePanel } from '../use-message-panel';
import MessageRecords from './message-records.vue';

const props = defineProps<{ erpOrigin: string }>();
const {
  recipients,
  recipientId,
  recipientLoading,
  recipientError,
  loadRecipients,
  records,
  saved,
  name,
  body,
  loading,
  saving,
  stale,
  busy,
  locked,
  dirty,
  templateError,
  notice,
  messageContent,
  sending,
  querying,
  sendError,
  pendingRequest,
  hasPendingChanges,
  validationError,
  renderedBody,
  byteCount,
  canSave,
  canSend,
  loadTemplate,
  saveTemplate,
  queryResult,
  sendTest,
  canClose
} = useMessagePanel(() => props.erpOrigin);
defineExpose({ canClose, hasPendingChanges });

const bodyInput = ref<InputInstance>();

/** 在光标处插入变量，插完光标停在变量后面 */
async function insertVariable(variable: MessageVariable) {
  const input = bodyInput.value?.textarea;
  if (!input || locked.value) return;
  const value = `{{${variable}}}`;
  const end = input.selectionStart + value.length;
  body.value = body.value.slice(0, input.selectionStart) + value + body.value.slice(input.selectionEnd);
  await nextTick();
  input.focus();
  input.setSelectionRange(end, end);
}
</script>

<template>
  <div class="flex-col gap-12px">
    <ElAlert v-if="notice" :title="notice" type="success" :closable="false" show-icon role="status" />
    <ElAlert v-if="templateError" :title="templateError" type="error" :closable="false" show-icon>
      <ElButton size="small" :disabled="busy" @click="loadTemplate">重新加载模板</ElButton>
    </ElAlert>
    <p v-if="loading && !saved" class="p-32px text-center text-secondary" role="status">正在读取消息模板…</p>
    <div v-else-if="saved" class="message-grid">
      <PagePanel title="通用通知模板" note="纯文本，只有这一条">
        <ElForm label-position="top" @submit.prevent>
          <ElFormItem label="模板名称">
            <ElInput id="wecom-message-name" v-model="name" class="w-240px!" maxlength="50" :disabled="locked" />
            <p class="help">便于管理员识别，不会作为额外标题发送。</p>
          </ElFormItem>
          <ElFormItem label="消息正文">
            <ElInput
              id="wecom-message-body"
              ref="bodyInput"
              v-model="body"
              type="textarea"
              :rows="8"
              maxlength="8192"
              spellcheck="false"
              :disabled="locked"
            />
          </ElFormItem>
          <div class="flex-y-center flex-wrap gap-8px" role="group" aria-label="插入模板变量">
            <span class="text-secondary">插入变量</span>
            <ElButton
              v-for="variable in messageVariables"
              :key="variable"
              class="ml-0!"
              size="small"
              :disabled="locked"
              @click="insertVariable(variable)"
            >
              {{ variable }}
            </ElButton>
            <strong
              class="byte-count ml-auto font-500"
              :class="{ 'text-danger': byteCount > MAX_BYTES }"
              aria-live="polite"
            >
              {{ byteCount }} / {{ MAX_BYTES }} 字节
            </strong>
          </div>
          <p v-if="validationError" class="mt-8px text-danger" role="alert">{{ validationError }}</p>
          <p v-else-if="byteCount > MAX_BYTES" class="mt-8px text-danger" role="alert">
            正文超过 2048 字节，请缩短内容后再发送。
          </p>
          <div class="mt-16px flex-y-center gap-12px">
            <span :class="dirty ? 'text-warning' : 'text-secondary'">
              {{ dirty ? '修改尚未保存，请先保存模板再测试' : '模板已保存，可发送测试' }}
            </span>
            <ElButton class="ml-auto" type="primary" :disabled="!canSave" @click="saveTemplate">
              {{ saving ? '正在保存…' : '保存模板' }}
            </ElButton>
          </div>
        </ElForm>
      </PagePanel>

      <div class="flex-col gap-12px">
        <PagePanel title="消息预览" note="随正文实时变化">
          <p class="message-bubble">{{ renderedBody }}</p>
          <p class="help">发送时间为预览值，实际时间及字节数以服务端为准；显示样式由企业微信客户端决定。</p>
        </PagePanel>
        <PagePanel title="测试发送" note="只发给一位已绑定员工">
          <ElForm label-position="top" @submit.prevent>
            <ElFormItem label="接收员工">
              <ElSelect
                v-model="recipientId"
                class="w-240px!"
                filterable
                aria-label="接收员工"
                :empty-values="[null, undefined]"
                :placeholder="recipientLoading ? '正在读取已绑定员工…' : '请选择已绑定员工'"
                :disabled="recipientLoading || sending || Boolean(pendingRequest)"
              >
                <ElOption value="" label="请选择已绑定员工" />
                <ElOption
                  v-for="item in recipients"
                  :key="item.id"
                  :value="item.id"
                  :label="`${item.employee_name} · ${item.employee_code}`"
                />
              </ElSelect>
              <p class="help">
                {{
                  !recipientLoading && !recipientError && !recipients.length
                    ? '暂无可用的已绑定员工，请先在“员工管理”中核对。'
                    : '仅显示已绑定且未停用的员工。'
                }}
              </p>
            </ElFormItem>
            <ElAlert v-if="recipientError" :title="recipientError" type="error" :closable="false" show-icon>
              <ElButton size="small" :disabled="recipientLoading" @click="loadRecipients">重新读取员工</ElButton>
            </ElAlert>
            <ElFormItem label="测试内容">
              <ElInput
                id="wecom-message-content"
                v-model="messageContent"
                type="textarea"
                :rows="3"
                maxlength="2048"
                :disabled="sending || Boolean(pendingRequest)"
              />
            </ElFormItem>
            <div class="flex-y-center gap-12px">
              <span class="text-12px text-secondary">按已保存的模板发送，发送结果不代表对方已读。</span>
              <ElButton class="ml-auto" type="primary" :disabled="!canSend" @click="sendTest">
                {{ sending ? '正在发送…' : '发送测试' }}
              </ElButton>
            </div>
            <ElAlert v-if="sendError" class="mt-12px" :title="sendError" type="error" :closable="false" show-icon>
              <ElButton v-if="stale" size="small" :disabled="busy" @click="loadTemplate">重新加载模板</ElButton>
              <ElButton v-if="pendingRequest" size="small" :disabled="sending || querying" @click="queryResult">
                {{ querying ? '正在查询…' : '查询发送结果' }}
              </ElButton>
            </ElAlert>
          </ElForm>
        </PagePanel>
      </div>
    </div>
    <MessageRecords :records="records" />
  </div>
</template>

<style scoped lang="scss">
.message-grid {
  display: grid;
  align-items: start;
  gap: 12px;
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

.message-bubble {
  padding: 12px 16px;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-subtle);
  line-height: 22px;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

.help {
  width: 100%;
  margin-top: 4px;
  color: var(--erp-color-text-secondary);
  font-size: 12px;
  line-height: 18px;
}
</style>
