<script setup lang="ts">
import FactList from '@/components/page/fact-list.vue';
import PagePanel from '@/components/page/page-panel.vue';
import { formatDayOffsets } from '../../templateDisplay';
import { injectTemplateEditor } from '../use-template-editor';

/** 整套模板的名称、发送日和备注；审定后只读 */
const { detail, editable, busy, settingsForm, settingsDirty, saveSettings } = injectTemplateEditor();
</script>

<template>
  <PagePanel v-if="detail" title="模板设置">
    <template v-if="editable" #actions>
      <ElButton data-testid="save-settings" :disabled="busy || !settingsDirty" @click="saveSettings">保存设置</ElButton>
    </template>
    <ElForm v-if="editable" label-position="top" class="settings-form" @submit.prevent>
      <ElFormItem label="名称"><ElInput v-model="settingsForm.name" maxlength="150" /></ElFormItem>
      <ElFormItem label="发送日（第几天发，逗号隔开）"><ElInput v-model="settingsForm.days" /></ElFormItem>
      <ElFormItem label="备注"><ElInput v-model="settingsForm.notes" type="textarea" :rows="2" /></ElFormItem>
    </ElForm>
    <FactList
      v-else
      :label-width="48"
      :facts="[
        { label: '发送日', value: formatDayOffsets(detail.day_offsets) },
        { label: '备注', value: detail.notes }
      ]"
    />
  </PagePanel>
</template>

<style scoped lang="scss">
.settings-form :deep(.el-form-item) {
  margin-bottom: 10px;
}
</style>
