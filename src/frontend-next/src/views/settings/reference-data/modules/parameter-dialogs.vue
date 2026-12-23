<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { ReferenceDataSummary } from '@/types/referenceData';
import type { ParameterEditor } from '../use-parameter-editor';

const { editor } = defineProps<{ editor: ParameterEditor; summary: ReferenceDataSummary }>();
const { parameterDialogVisible, parameterSaving, parameterError, parameterEditor, parameterForm } = editor;
const { publishDialogVisible, publishSaving, publishError, publishNotes, saveParameter, confirmPublish } = editor;
const dateFormats = ['YYYY-MM-DD', 'DD/MM/YYYY', 'MM/DD/YYYY'];
</script>

<template>
  <AppWindowDialog v-model="parameterDialogVisible" title="编辑业务参数" :width="480" destroy-on-close>
    <template v-if="parameterEditor">
      <ElAlert v-if="parameterError" class="mb-12px" :title="parameterError" type="error" :closable="false" show-icon />
      <strong class="block font-600">{{ parameterEditor.chinese_name }}</strong>
      <span class="mb-12px block text-12px text-secondary">{{ parameterEditor.code }}</span>
      <ElInputNumber
        v-if="parameterEditor.value_type === 'INTEGER'"
        v-model="parameterForm.numberValue"
        :min="parameterEditor.validation_rules.min"
        :max="parameterEditor.validation_rules.max"
        controls-position="right"
      />
      <ElSwitch v-else-if="parameterEditor.value_type === 'BOOLEAN'" v-model="parameterForm.booleanValue" />
      <ElSelect
        v-else-if="parameterEditor.value_type === 'DATE_FORMAT'"
        v-model="parameterForm.stringValue"
        class="w-200px!"
      >
        <ElOption v-for="item in dateFormats" :key="item" :label="item" :value="item" />
      </ElSelect>
      <ElInput v-else v-model="parameterForm.stringValue" class="w-240px!" clearable placeholder="留空表示未配置" />
      <p class="mt-8px text-secondary">{{ parameterEditor.description || '该值发布后对全局业务生效。' }}</p>
    </template>
    <template #footer>
      <ElButton @click="parameterDialogVisible = false">取消</ElButton>
      <ElButton type="primary" :loading="parameterSaving" @click="saveParameter">保存草稿</ElButton>
    </template>
  </AppWindowDialog>

  <AppWindowDialog v-model="publishDialogVisible" title="发布配置版本" :width="520" destroy-on-close>
    <ElAlert v-if="publishError" class="mb-12px" :title="publishError" type="error" :closable="false" show-icon />
    <p class="mb-12px">
      将把
      <strong class="font-600">{{ summary.pending_changes }} 项</strong>
      待发布变更生成为版本 v{{
        (summary.config_version ?? 0) + 1
      }}，生成后不能修改。业务页面只读取最近一次成功发布的配置。
    </p>
    <ElForm label-position="top" @submit.prevent>
      <ElFormItem label="发布说明" required>
        <ElInput
          v-model="publishNotes"
          type="textarea"
          :rows="4"
          maxlength="500"
          show-word-limit
          placeholder="请说明本次配置变更内容"
        />
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton @click="publishDialogVisible = false">取消</ElButton>
      <ElButton type="primary" :loading="publishSaving" @click="confirmPublish">确认发布</ElButton>
    </template>
  </AppWindowDialog>
</template>
