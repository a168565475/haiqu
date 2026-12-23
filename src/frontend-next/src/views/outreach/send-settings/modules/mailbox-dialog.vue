<script setup lang="ts">
import { computed } from 'vue';
import { formatDateTime } from '@/utils/format';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { MailboxDialog } from '../use-mailbox-dialog';
import ServerFields from './server-fields.vue';

const props = defineProps<{ dialog: MailboxDialog; mailboxBusy: string }>();
const {
  imapVisible,
  imapMailboxId,
  imapForm,
  newPassword,
  saveError,
  testing,
  sendingTest,
  testTo,
  testResult,
  imapMailbox,
  imapDirty,
  securityChanged,
  saveImap,
  testSend,
  testReceive
} = props.dialog;

const lastRead = computed(() => {
  const box = imapMailbox.value;
  if (!box?.imap_checked_at && !box?.imap_error_code) return null;
  const error = box.imap_error_code ? `${box.imap_error_code}：${box.imap_error_detail}` : '';
  return { time: formatDateTime(box.imap_checked_at), error };
});
</script>

<template>
  <AppWindowDialog
    v-model="imapVisible"
    :title="`邮箱设置：${imapMailbox?.email_address || ''}`"
    :width="760"
    :close-on-click-modal="false"
  >
    <ElForm label-position="top" data-testid="mailbox-form" @submit.prevent>
      <h3 class="mb-8px font-600">账号</h3>
      <div class="mailbox-fields">
        <ElFormItem label="发件人名字"><ElInput v-model="imapForm.display_name" maxlength="150" /></ElFormItem>
        <ElFormItem label="登录用户名">
          <ElInput v-model="imapForm.username" maxlength="254" autocomplete="off" />
        </ElFormItem>
        <ElFormItem label="新密码或授权码">
          <ElInput
            v-model="newPassword"
            type="password"
            show-password
            autocomplete="new-password"
            maxlength="500"
            placeholder="不换就留空"
          />
        </ElFormItem>
      </div>
      <div class="mb-8px flex-y-center gap-12px">
        <h3 class="font-600">发信</h3>
        <ElSwitch v-model="imapForm.use_for_sending" active-text="用来发信" />
      </div>
      <div class="mailbox-fields">
        <ServerFields
          v-model:host="imapForm.smtp_host"
          v-model:security="imapForm.smtp_security"
          v-model:port="imapForm.smtp_port"
          name="发信"
        />
      </div>
      <div class="mb-8px flex-y-center gap-12px">
        <h3 class="font-600">收信</h3>
        <ElSwitch v-model="imapForm.imap_enabled" active-text="读这个邮箱" />
        <span v-if="lastRead" class="text-12px text-secondary">
          上次读信 {{ lastRead.time }}
          <span v-if="lastRead.error" class="text-danger">{{ lastRead.error }}</span>
        </span>
      </div>
      <div class="mailbox-fields">
        <ServerFields
          v-model:host="imapForm.imap_host"
          v-model:security="imapForm.imap_security"
          v-model:port="imapForm.imap_port"
          name="收信"
          placeholder="例如 imap.exmail.qq.com"
          @security-change="securityChanged"
        />
      </div>
      <ElFormItem label="签名">
        <ElInput v-model="imapForm.signature" type="textarea" :rows="4" maxlength="2000" />
      </ElFormItem>
      <div class="flex items-end gap-8px">
        <ElFormItem label="测试收件地址" class="w-224px mb-0!"><ElInput v-model="testTo" maxlength="254" /></ElFormItem>
        <ElButton :loading="sendingTest" :disabled="!testTo.trim()" @click="testSend">测试发信</ElButton>
        <ElButton :loading="testing" :disabled="!imapMailbox?.imap_host" @click="testReceive">测试收信</ElButton>
      </div>
    </ElForm>
    <template #footer>
      <div class="flex-col gap-8px">
        <ElAlert
          v-if="testResult"
          :title="testResult.message"
          :type="testResult.ok ? 'success' : 'error'"
          :closable="false"
          show-icon
        />
        <ElAlert v-if="saveError" type="error" show-icon :closable="false" :title="saveError" />
        <div class="flex justify-end gap-8px">
          <ElButton @click="imapVisible = false">关闭</ElButton>
          <ElButton type="primary" :loading="mailboxBusy === imapMailboxId" :disabled="!imapDirty" @click="saveImap">
            保存
          </ElButton>
        </div>
      </div>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.mailbox-fields {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0 16px;
  margin-bottom: 4px;
}
</style>
