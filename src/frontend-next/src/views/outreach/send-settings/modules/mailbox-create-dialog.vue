<script setup lang="ts">
import { reactive, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import { createSendingMailbox, outreachErrorMessage } from '@/api/outreach';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { SendSettingsPage, Versioned } from '@/types/outreach';
import { newMailbox, presetServers } from '../mailbox-form';
import ServerFields from './server-fields.vue';

const visible = defineModel<boolean>({ required: true });
const emit = defineEmits<{ created: [result: Versioned<SendSettingsPage>] }>();

const adding = ref(false);
const addError = ref('');
const addForm = reactive(newMailbox());

// 打开时是空白表单，关掉后页面里不留填过的密码
watch(visible, () => {
  Object.assign(addForm, newMailbox());
  addError.value = '';
});

function fillPreset() {
  Object.assign(addForm, presetServers(addForm));
}

async function submitAdd() {
  if (!addForm.email_address.trim() || !addForm.display_name.trim() || !addForm.password || !addForm.smtp_host.trim()) {
    ElMessage.warning('邮箱地址、发件人名字、密码或授权码、发信服务器都要填');
    return;
  }
  adding.value = true;
  addError.value = '';
  try {
    const result = await createSendingMailbox({
      ...addForm,
      email_address: addForm.email_address.trim(),
      smtp_host: addForm.smtp_host.trim(),
      imap_host: addForm.imap_host.trim()
    });
    visible.value = false;
    emit('created', result);
    ElMessage.success('已添加');
  } catch (error) {
    addError.value = outreachErrorMessage(error);
  } finally {
    adding.value = false;
  }
}
</script>

<template>
  <AppWindowDialog v-model="visible" title="新增邮箱" :width="760" :close-on-click-modal="false" :minimizable="false">
    <ElForm label-position="top" data-testid="mailbox-create-form" @submit.prevent>
      <div class="grid grid-cols-4 gap-x-16px">
        <ElFormItem label="邮箱地址" required>
          <ElInput v-model="addForm.email_address" maxlength="254" @blur="fillPreset" />
        </ElFormItem>
        <ElFormItem label="发件人名字" required>
          <ElInput v-model="addForm.display_name" maxlength="150" />
        </ElFormItem>
        <ElFormItem label="登录用户名">
          <ElInput v-model="addForm.username" :placeholder="addForm.email_address" maxlength="254" autocomplete="off" />
        </ElFormItem>
        <ElFormItem label="密码或授权码" required>
          <ElInput
            v-model="addForm.password"
            type="password"
            show-password
            autocomplete="new-password"
            maxlength="500"
          />
        </ElFormItem>
      </div>
      <div class="grid grid-cols-3 gap-x-16px">
        <ServerFields
          v-model:host="addForm.smtp_host"
          v-model:security="addForm.smtp_security"
          v-model:port="addForm.smtp_port"
          name="发信"
          required
        />
        <ServerFields
          v-model:host="addForm.imap_host"
          v-model:security="addForm.imap_security"
          v-model:port="addForm.imap_port"
          name="收信"
        />
      </div>
    </ElForm>
    <ElAlert v-if="addError" type="error" show-icon :closable="false" :title="addError" />
    <template #footer>
      <ElButton @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="adding" @click="submitAdd">添加</ElButton>
    </template>
  </AppWindowDialog>
</template>
