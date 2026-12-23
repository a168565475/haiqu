<script setup lang="ts">
import { reactive, ref, watch } from 'vue';
import { ElMessage } from 'element-plus';
import * as api from '@/api/attendance';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { WorkbenchConfig } from '@/types/attendance';

/** 同步员工、离职联动和每晚推送。密钥只写不读，留空表示不改 */
const props = defineProps<{ config?: WorkbenchConfig }>();
const open = defineModel<boolean>({ required: true });
const emit = defineEmits<{ saved: [] }>();

const defaultCallbackUrl = 'https://erp.cnhitree.com/api/v1/attendance/wecom-contacts-callback/';
const switches = [
  { key: 'auto_sync_employees', label: '同步时自动建员工', note: '发现企微新成员自动建 ERP 员工档案（不开登录账号）' },
  { key: 'sync_leave_to_wecom', label: '离职同步禁用企微', note: 'ERP 办理离职时自动禁用企业微信账号' },
  { key: 'nightly_push_enabled', label: '开启每晚日报推送', note: '需启用定时任务，日报不含工资' }
] as const;
const secrets = [
  {
    key: 'contacts_secret',
    saved: 'has_contacts_secret',
    label: '通讯录同步 Secret',
    hint: '填企业微信「管理工具 → 通讯录同步」Secret'
  },
  {
    key: 'contacts_callback_token',
    saved: 'has_contacts_callback_token',
    label: '接收事件 Token',
    hint: '填企业微信接收事件服务器里的 Token'
  },
  {
    key: 'contacts_callback_aes_key',
    saved: 'has_contacts_callback_aes_key',
    label: 'EncodingAESKey',
    hint: '填企业微信接收事件服务器里的 43 位 EncodingAESKey'
  }
] as const;

const form = reactive({
  default_base_salary: 0,
  default_full_attendance_bonus: 100,
  auto_sync_employees: true,
  nightly_push_enabled: true,
  nightly_push_user_ids_text: '',
  sync_leave_to_wecom: true,
  contacts_secret: '',
  contacts_callback_token: '',
  contacts_callback_aes_key: ''
});
const saving = ref(false);
const error = ref('');

watch(open, shown => {
  const { config } = props;
  if (!shown || !config) return;
  error.value = '';
  form.default_base_salary = config.default_base_salary ?? 0;
  form.default_full_attendance_bonus = config.default_full_attendance_bonus ?? 100;
  form.auto_sync_employees = config.auto_sync_employees ?? true;
  form.nightly_push_enabled = config.nightly_push_enabled ?? true;
  form.nightly_push_user_ids_text = (config.nightly_push_user_ids ?? []).join(', ');
  form.sync_leave_to_wecom = config.sync_leave_to_wecom ?? true;
  for (const item of secrets) form[item.key] = '';
});

function payload() {
  const filled = secrets.map(item => [item.key, form[item.key].trim()]).filter(([, value]) => value);
  return {
    default_base_salary: form.default_base_salary,
    default_full_attendance_bonus: form.default_full_attendance_bonus,
    auto_sync_employees: form.auto_sync_employees,
    nightly_push_enabled: form.nightly_push_enabled,
    nightly_push_user_ids: form.nightly_push_user_ids_text
      .split(/[,，\s]+/)
      .map(text => text.trim())
      .filter(Boolean),
    sync_leave_to_wecom: form.sync_leave_to_wecom,
    ...Object.fromEntries(filled)
  };
}

async function saveConfig() {
  if (saving.value) return;
  saving.value = true;
  error.value = '';
  try {
    await api.saveAttendanceWorkbenchConfig(payload());
    ElMessage.success('已保存同步与推送配置');
    open.value = false;
    emit('saved');
  } catch (cause) {
    error.value = api.workbenchError(cause);
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <AppWindowDialog v-model="open" title="同步与每晚推送设置" :width="640">
    <ElForm label-width="140px" @submit.prevent>
      <ElFormItem label="默认全勤奖">
        <ElInputNumber
          v-model="form.default_full_attendance_bonus"
          class="!w-112px"
          :controls="false"
          :min="0"
          :step="50"
          :precision="2"
        />
        <span class="ml-8px text-secondary">元/月（基础工资请在「薪资档案」按人设置）</span>
      </ElFormItem>
      <ElFormItem v-for="item in switches" :key="item.key" :label="item.label">
        <ElSwitch v-model="form[item.key]" :aria-label="item.label" />
        <span class="ml-8px text-secondary">{{ item.note }}</span>
      </ElFormItem>
      <ElFormItem label="企微接收人账号">
        <ElInput
          v-model="form.nightly_push_user_ids_text"
          placeholder="多个企业微信 userid 用逗号隔开，例如 zhangsan, lisi"
        />
      </ElFormItem>
      <ElFormItem label="接收事件服务器 URL">
        <ElInput :model-value="config?.contacts_callback_url || defaultCallbackUrl" readonly />
      </ElFormItem>
      <ElFormItem v-for="item in secrets" :key="item.key" :label="item.label">
        <ElInput
          v-model="form[item.key]"
          type="password"
          show-password
          autocomplete="new-password"
          :placeholder="config?.[item.saved] ? '已加密保存（留空不修改）' : item.hint"
        />
      </ElFormItem>
    </ElForm>
    <ElAlert v-if="error" type="error" :title="error" show-icon :closable="false" />
    <template #footer>
      <ElButton @click="open = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="saveConfig">保存设置</ElButton>
    </template>
  </AppWindowDialog>
</template>
