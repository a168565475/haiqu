<script setup lang="ts">
import { onMounted, ref, useTemplateRef } from 'vue';
import { useRouter } from 'vue-router';
import { ElMessage, ElMessageBox } from 'element-plus';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import StatusTag from '@/components/list/status-tag.vue';
import { useAuthStore } from '@/stores/auth';
import AuditDialog from './modules/audit-dialog.vue';
import ConfigPanel from './modules/config-panel.vue';
import MessagePanel from './modules/message-panel.vue';
import { useWeComConfig } from './use-wecom-config';

type TabId = 'config' | 'messages';

const auth = useAuthStore();
const router = useRouter();
const state = useWeComConfig();
const { permitted, config, notice, dirty, saving, checking, canSave, canCheck, loadConfig, saveConfig } = state;
const { checkConnection } = state;

const tabs: Array<{ id: TabId; name: string }> = [
  { id: 'config', name: '接入配置' },
  { id: 'messages', name: '消息模板' }
];
const tab = ref<TabId>('config');
const messagesOpened = ref(false);
const auditVisible = ref(false);
const messagePanel = useTemplateRef('messagePanel');

function selectTab(value: TabId) {
  tab.value = value;
  if (value === 'messages') messagesOpened.value = true;
}

function tabKey(event: KeyboardEvent) {
  const other = tab.value === 'config' ? 'messages' : 'config';
  const targets: Record<string, TabId> = {
    Home: 'config',
    End: 'messages',
    ArrowLeft: other,
    ArrowRight: other
  };
  const target = targets[event.key];
  if (!target) return;
  event.preventDefault();
  selectTab(target);
  document.getElementById(`wecom-tab-${target}`)?.focus();
}

async function canClose() {
  if (saving.value || checking.value) {
    ElMessage.warning('配置正在保存或检查连接，请稍候再关闭。');
    return false;
  }
  if (dirty.value) {
    try {
      await ElMessageBox.confirm('企业微信配置有未保存的修改，确定放弃并离开吗？', '未保存的修改', {
        confirmButtonText: '放弃修改',
        cancelButtonText: '继续编辑',
        type: 'warning'
      });
    } catch (action) {
      if (action === 'cancel' || action === 'close') return false;
      throw action;
    }
  }
  return messagePanel.value?.canClose() ?? true;
}
defineExpose({ canClose });

useUnsavedChanges(
  () => dirty.value || saving.value || checking.value || Boolean(messagePanel.value?.hasPendingChanges)
);
onMounted(loadConfig);
</script>

<template>
  <section v-if="!permitted" class="flex-col-center gap-8px p-48px">
    <h1 class="text-16px font-600">无企业微信管理权限</h1>
    <p class="text-secondary">当前账号不能维护企业微信配置，请联系 admin。</p>
  </section>
  <section v-else class="flex-col gap-12px" aria-label="企业微信管理">
    <header class="flex-y-center flex-wrap gap-8px">
      <h1 class="text-20px font-600 leading-28px">企业微信管理</h1>
      <StatusTag :tone="config?.enabled ? 'done' : 'neutral'" :label="config?.enabled ? '已启用' : '未启用'" />
      <ElButton v-if="auth.canReadAccessDirectory" link type="primary" @click="router.push({ name: 'employee-list' })">
        进入员工管理 →
      </ElButton>
      <ElButton
        v-if="auth.hasPermission('attendance.view_attendance')"
        class="ml-0!"
        link
        type="primary"
        @click="router.push({ name: 'attendance-workbench' })"
      >
        进入考勤月表 →
      </ElButton>
      <div v-if="tab === 'config'" class="ml-auto flex gap-8px">
        <ElButton @click="auditVisible = true">操作记录</ElButton>
        <ElButton class="ml-0!" :disabled="!canCheck" @click="checkConnection">
          {{ checking ? '正在检查…' : '检查连接' }}
        </ElButton>
        <ElButton class="ml-0!" type="primary" :disabled="!canSave" @click="saveConfig">
          {{ saving ? '正在保存…' : '保存配置' }}
        </ElButton>
      </div>
    </header>
    <div class="tabs" role="tablist" aria-label="企业微信管理功能" @keydown="tabKey">
      <button
        v-for="item in tabs"
        :id="`wecom-tab-${item.id}`"
        :key="item.id"
        type="button"
        role="tab"
        :aria-selected="tab === item.id"
        :aria-controls="`wecom-${item.id}-panel`"
        :tabindex="tab === item.id ? 0 : -1"
        @click="selectTab(item.id)"
      >
        {{ item.name }}
      </button>
    </div>
    <ElAlert v-if="notice" :title="notice" type="success" :closable="false" show-icon role="status" />
    <div
      v-if="messagesOpened"
      v-show="tab === 'messages'"
      id="wecom-messages-panel"
      role="tabpanel"
      aria-labelledby="wecom-tab-messages"
    >
      <MessagePanel ref="messagePanel" :erp-origin="config?.erp_origin || ''" />
    </div>
    <div v-show="tab === 'config'" id="wecom-config-panel" role="tabpanel" aria-labelledby="wecom-tab-config">
      <ConfigPanel :state="state" />
    </div>
    <AuditDialog v-model="auditVisible" />
  </section>
</template>

<style scoped lang="scss">
.tabs {
  display: flex;
  gap: 24px;
  border-bottom: 1px solid var(--erp-color-border);

  button {
    padding: 6px 2px;
    border-bottom: 2px solid transparent;
    color: var(--erp-color-text-secondary);
    background: transparent;
    font-size: 14px;

    &[aria-selected='true'] {
      border-color: var(--erp-color-brand);
      color: var(--erp-color-selected-text);
      font-weight: 600;
    }
  }
}
</style>
