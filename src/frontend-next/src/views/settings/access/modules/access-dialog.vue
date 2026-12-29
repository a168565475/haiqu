<script setup lang="ts">
import { computed } from 'vue';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { useAccessContext } from '../access-context';
import { dialogTitles } from '../access-text';
import type { DialogKind } from '../access-text';
import DialogPeople from './dialog-people.vue';
import DialogRecords from './dialog-records.vue';
import DialogRoles from './dialog-roles.vue';
import DialogTeams from './dialog-teams.vue';

const peopleDialogs: DialogKind[] = ['employeeName', 'assign', 'account', 'username', 'password', 'status'];
const teamDialogs: DialogKind[] = ['newTeam', 'editTeam', 'teamStatus', 'members'];
const recordDialogs: DialogKind[] = ['effective', 'audit'];

const { data, dialogs, load } = useAccessContext();
const { saving, stale } = data;
const { dialog, dialogError, readOnlyDialog, confirmDisabled, close, beforeClose, submit, applyScope } = dialogs;

const content = computed(() => {
  const kind = dialog.value;
  if (!kind) return undefined;
  if (peopleDialogs.includes(kind)) return DialogPeople;
  if (teamDialogs.includes(kind)) return DialogTeams;
  return recordDialogs.includes(kind) ? DialogRecords : DialogRoles;
});
const title = computed(() => (dialog.value ? dialogTitles[dialog.value] : '权限管理'));

function reload() {
  close();
  load();
}
</script>

<template>
  <AppWindowDialog
    :model-value="Boolean(dialog)"
    :title="title"
    :width="dialog === 'effective' ? 900 : 720"
    :before-close="beforeClose"
    destroy-on-close
    @update:model-value="value => !value && close()"
  >
    <ElForm class="dialog-form" label-position="top" @submit.prevent>
      <ElAlert v-if="dialogError" :title="dialogError" type="error" :closable="false" show-icon>
        <ElButton v-if="stale" size="small" :disabled="saving" @click="reload">重新加载</ElButton>
      </ElAlert>
      <component :is="content" v-if="content" />
    </ElForm>
    <template #footer>
      <ElButton :disabled="saving" @click="close">{{ readOnlyDialog ? '关闭' : '取消' }}</ElButton>
      <ElButton v-if="dialog === 'resources'" type="primary" :disabled="saving || stale" @click="applyScope">
        应用到待保存配置
      </ElButton>
      <ElButton v-else-if="!readOnlyDialog" type="primary" :disabled="confirmDisabled" @click="submit">
        {{ saving ? '保存中…' : '确认保存' }}
      </ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.dialog-form {
  display: flex;
  flex-direction: column;
  gap: 8px;

  :deep(.el-form-item) {
    margin-bottom: 8px;
  }

  :deep(input[type='checkbox']) {
    accent-color: var(--erp-color-brand);
  }

  :deep(.access-check-grid) {
    display: grid;
    gap: 10px 16px;
    grid-template-columns: repeat(auto-fill, minmax(190px, 1fr));

    label {
      display: flex;
      align-items: center;
      gap: 8px;
    }
  }
}
</style>
