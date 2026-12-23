<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { NotificationRule } from '@/types/notifications';
import type { RuleEditor } from '../use-rule-editor';
import RulePreview from './rule-preview.vue';

const { editor } = defineProps<{ editor: RuleEditor; roleNames: (rule: NotificationRule) => string }>();
const { dialogVisible, selected, form, busy, saving, sending, stale, etag, operationError, availableRoles } = editor;
const { awaitingOutcome, applyDefaultCardBody, saveRule, closeDialog } = editor;
</script>

<template>
  <AppWindowDialog
    v-model="dialogVisible"
    title="编辑通知规则"
    :width="1000"
    :min-width="280"
    :close-on-click-modal="false"
    :before-close="closeDialog"
    destroy-on-close
  >
    <div v-if="selected" class="dialog-grid">
      <ElForm class="editor" label-position="top" @submit.prevent>
        <p class="mb-12px text-secondary">{{ selected.display_name }} · {{ selected.event_code }}</p>
        <div class="flex gap-16px">
          <ElFormItem label="模板名称" label-for="notification-name">
            <ElInput id="notification-name" v-model="form.name" class="w-200px!" :disabled="busy" maxlength="100" />
          </ElFormItem>
          <ElFormItem class="flex-1" label="标题" label-for="notification-title">
            <ElInput id="notification-title" v-model="form.title_template" :disabled="busy" maxlength="200" />
          </ElFormItem>
        </div>
        <ElFormItem label="正文" label-for="notification-body">
          <ElInput
            id="notification-body"
            v-model="form.body_template"
            type="textarea"
            :rows="6"
            :disabled="busy"
            maxlength="8192"
          />
        </ElFormItem>
        <div class="mb-12px">
          <ElButton size="small" :disabled="busy || awaitingOutcome" @click="applyDefaultCardBody">
            套用默认卡片正文
          </ElButton>
          <span class="ml-8px text-12px text-secondary">只替换上面的正文，其他内容不变，也不会自动保存。</span>
        </div>
        <p v-if="selected.recipient_scope === 'INBOUND_OWNER'" class="mb-12px">
          仅通知有查看权限的负责业务员，主管和超级管理员不接收。
        </p>
        <div class="flex flex-wrap gap-x-16px">
          <ElFormItem
            v-if="selected.recipient_scope !== 'INBOUND_OWNER'"
            label="接收角色"
            label-for="notification-roles"
          >
            <ElSelect
              id="notification-roles"
              v-model="form.recipient_role_codes"
              class="w-240px!"
              :disabled="busy"
              multiple
              filterable
              collapse-tags
              collapse-tags-tooltip
              placeholder="选择角色"
            >
              <ElOption
                v-for="role in availableRoles"
                :key="role.role_code"
                :label="role.display_name"
                :value="role.role_code"
              />
            </ElSelect>
          </ElFormItem>
          <ElFormItem label="接收范围" label-for="notification-scope">
            <ElSelect id="notification-scope" v-model="form.recipient_scope" class="w-200px!" :disabled="busy">
              <ElOption
                v-for="scope in selected.supported_scopes"
                :key="scope"
                :label="selected.scope_labels[scope] || scope"
                :value="scope"
              />
            </ElSelect>
          </ElFormItem>
          <ElFormItem label="启用规则">
            <ElSwitch v-model="form.enabled" :disabled="busy" aria-label="启用规则" />
          </ElFormItem>
        </div>
      </ElForm>
      <RulePreview :editor="editor" :role-names="roleNames" />
    </div>
    <template #footer>
      <p v-if="operationError" class="mr-12px flex-1 text-left text-danger" role="alert">{{ operationError }}</p>
      <ElButton :disabled="busy" @click="closeDialog()">取消</ElButton>
      <ElButton type="primary" :loading="saving" :disabled="sending || stale || !etag" @click="saveRule">保存</ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.dialog-grid {
  display: grid;
  align-items: start;
  gap: 24px;
  grid-template-columns: minmax(0, 1fr) minmax(0, 400px);
}
</style>
