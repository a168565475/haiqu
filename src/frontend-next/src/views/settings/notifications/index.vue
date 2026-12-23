<script setup lang="ts">
import { onBeforeUnmount, onMounted, watch } from 'vue';
import { ElMessage } from 'element-plus';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import { useAuthStore } from '@/stores/auth';
import RuleDialog from './modules/rule-dialog.vue';
import RuleTable from './modules/rule-table.vue';
import { useRuleEditor } from './use-rule-editor';
import { useRuleList } from './use-rule-list';

const auth = useAuthStore();
const list = useRuleList();
const editor = useRuleEditor(list);
const { permitted, forbidden, canManage, rules, loading, loadError, notice, activeGroup, groupedRules } = list;
const { loadRules, roleNames } = list;
const { dialogVisible, busy, checking, previewing, edited, openEditor } = editor;

function clearPage() {
  list.clearList();
  editor.clearEditor();
}

function canClose() {
  if (busy.value || checking.value || previewing.value) {
    ElMessage.warning('通知规则操作进行中，请稍候再关闭。');
    return false;
  }
  if (dialogVisible.value) {
    ElMessage.warning('请先保存或取消当前通知规则编辑。');
    return false;
  }
  return true;
}
defineExpose({ canClose });

useUnsavedChanges(() => edited.value || busy.value);
watch(
  [permitted, () => auth.user?.id],
  () => {
    clearPage();
    forbidden.value = false;
    if (permitted.value) loadRules();
  },
  { flush: 'sync' }
);
onMounted(loadRules);
onBeforeUnmount(clearPage);
</script>

<template>
  <section class="flex-col gap-12px" aria-label="通知规则">
    <header class="flex-y-center gap-12px">
      <h1 class="text-20px font-600 leading-28px">通知规则</h1>
      <span class="text-secondary">每种业务事件通知谁、消息怎么写</span>
      <ElButton class="ml-auto" :disabled="!canManage || loading || busy" @click="loadRules">刷新</ElButton>
    </header>
    <ElAlert v-if="notice" :title="notice" type="success" :closable="false" show-icon role="status" />
    <ElAlert v-if="loadError" :title="loadError" type="error" :closable="false" show-icon />
    <p v-if="!canManage" class="p-32px text-center text-secondary">当前账号没有通知规则管理权限。</p>
    <p v-else-if="loading" class="p-32px text-center text-secondary" role="status">正在读取通知规则…</p>
    <p v-else-if="!loadError && !rules.length" class="p-32px text-center text-secondary">暂无已登记通知规则。</p>
    <ElTabs v-else-if="!loadError" v-model="activeGroup" class="notification-rule-tabs">
      <ElTabPane v-for="group in groupedRules" :key="group.key" :name="group.key" :label="group.label">
        <div role="region" :aria-label="`${group.label}通知规则列表`" :data-notification-group="group.key">
          <RuleTable :rules="group.rules" :role-names="roleNames" @edit="openEditor" />
        </div>
      </ElTabPane>
    </ElTabs>
    <RuleDialog v-if="canManage" :editor="editor" :role-names="roleNames" />
  </section>
</template>
