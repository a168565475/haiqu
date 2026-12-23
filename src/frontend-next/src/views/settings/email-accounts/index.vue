<script setup lang="ts">
import { onMounted } from 'vue';
import { ElMessage } from 'element-plus';
import { Plus, Refresh } from '@element-plus/icons-vue';
import { formatDateTime } from '@/utils/format';
import ListPage from '@/components/list/list-page.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import TitleCell from '@/components/list/title-cell.vue';
import type { EmailAccount } from '@/types/emailAccount';
import AccountEditorDialog from './modules/account-editor.vue';
import TestDialog from './modules/test-dialog.vue';
import { useAccountEditor } from './use-account-editor';
import { useAccountList } from './use-account-list';
import { useAccountTest } from './use-account-test';

type ActionKey = 'test' | 'edit' | 'default' | 'toggle' | 'delete';

const { accounts, loading, errorMessage, pendingActions, loadAccounts, setDefault, toggleEnabled, removeAccount } =
  useAccountList();
const editor = useAccountEditor(loadAccounts);
const test = useAccountTest(loadAccounts);

const testStatus = {
  NOT_TESTED: { label: '未测试', tone: 'neutral' },
  SUCCESS: { label: '测试成功', tone: 'done' },
  FAILED: { label: '测试失败', tone: 'danger' }
} as const;

function rowActions(account: EmailAccount) {
  return [
    { key: 'edit' as const, label: '编辑' },
    { key: 'test' as const, label: '测试发送' },
    { key: 'default' as const, label: '设为默认', disabled: account.is_default || !account.is_enabled },
    { key: 'toggle' as const, label: account.is_enabled ? '停用' : '启用' },
    { key: 'delete' as const, label: '删除', danger: true, divided: true }
  ];
}

function handleAccountAction(command: ActionKey, account: EmailAccount) {
  const handlers = {
    test: test.openTest,
    edit: editor.openEdit,
    default: setDefault,
    toggle: toggleEnabled,
    delete: removeAccount
  };
  handlers[command](account);
}

function canClose(): boolean {
  if (editor.saving.value || test.sending.value || pendingActions.value) {
    ElMessage.warning('邮件账户操作进行中，请稍候再关闭。');
    return false;
  }
  if (editor.editorVisible.value || test.testingVisible.value) {
    ElMessage.warning('请先完成或取消当前邮件账户编辑或测试发送。');
    return false;
  }
  return true;
}
defineExpose({ canClose });

onMounted(loadAccounts);
</script>

<template>
  <ListPage title="邮件账户" data-testid="email-account-settings-page">
    <template #actions>
      <ElButton :icon="Refresh" :loading="loading" @click="loadAccounts">刷新</ElButton>
      <ElButton data-testid="create-email-account" type="primary" :icon="Plus" @click="editor.openCreate">
        新增邮件账户
      </ElButton>
    </template>
    <template #notice>
      <p class="text-secondary">
        请填写邮箱服务商提供的 SMTP 授权码或应用专用密码，不要填登录密码。密码会加密保存且不会再次显示。
      </p>
      <ElAlert v-if="errorMessage" :title="errorMessage" type="error" :closable="false" show-icon>
        <ElButton size="small" @click="loadAccounts">重试</ElButton>
      </ElAlert>
    </template>
    <div class="min-h-0 flex-1">
      <ElTable
        v-loading="loading"
        height="100%"
        :data="accounts"
        row-key="id"
        empty-text="暂无邮件账户，请先新增一个 SMTP 配置。"
      >
        <ElTableColumn label="邮件账户" min-width="180">
          <template #default="{ row }">
            <TitleCell :title="row.display_name" :note="row.sender_name || '未设置发件人名称'" />
          </template>
        </ElTableColumn>
        <ElTableColumn prop="sender_email" label="发件邮箱" min-width="200" show-overflow-tooltip />
        <ElTableColumn label="SMTP 服务器" min-width="200">
          <template #default="{ row }">
            <TitleCell :title="`${row.smtp_host}:${row.smtp_port}`" :note="row.smtp_security" />
          </template>
        </ElTableColumn>
        <ElTableColumn label="状态" width="150">
          <template #default="{ row }">
            <div class="flex gap-4px">
              <StatusTag :tone="row.is_enabled ? 'done' : 'neutral'" :label="row.is_enabled ? '已启用' : '已停用'" />
              <StatusTag v-if="row.is_default" tone="active" label="默认" />
            </div>
          </template>
        </ElTableColumn>
        <ElTableColumn label="最近测试" min-width="170">
          <template #default="{ row }">
            <StatusTag v-bind="testStatus[(row as EmailAccount).last_test_status]" />
            <span class="block text-12px text-secondary">{{ formatDateTime(row.last_tested_at) }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn label="操作" width="130" fixed="right">
          <template #default="{ row }">
            <RowActions
              :label="`${row.display_name}的更多操作`"
              :actions="rowActions(row)"
              @select="handleAccountAction($event, row)"
            />
          </template>
        </ElTableColumn>
      </ElTable>
    </div>
    <AccountEditorDialog :editor="editor" />
    <TestDialog :test="test" />
  </ListPage>
</template>
