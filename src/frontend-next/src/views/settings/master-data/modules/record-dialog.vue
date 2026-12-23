<script setup lang="ts">
import { computed, ref } from 'vue';
import type { FormInstance, FormRules } from 'element-plus';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { MasterField } from '../master-fields';
import type { MasterEditor } from '../use-master-editor';

const { editor } = defineProps<{ editor: MasterEditor }>();
const { dialogVisible, dialogTitle, saving, saveError, editingId, correctionMode, formData, formFields } = editor;
const { fieldOptions, loadLookup, saveRecord } = editor;

const formRef = ref<FormInstance>();
const rules = computed<FormRules>(() =>
  Object.fromEntries(
    formFields.value
      .filter(field => field.required)
      .map(field => [field.key, [{ required: true, message: `请填写${field.label}`, trigger: 'change' }]])
  )
);
const remoteMethod = (field: MasterField) =>
  field.lookup ? (query: string) => loadLookup(field.lookup!, query) : undefined;

async function submit() {
  if (await formRef.value?.validate().catch(() => false)) await saveRecord();
}
</script>

<template>
  <AppWindowDialog v-model="dialogVisible" :title="dialogTitle" :width="720" destroy-on-close>
    <ElAlert v-if="saveError" class="mb-12px" :title="saveError" type="error" :closable="false" show-icon />
    <ElAlert
      v-if="correctionMode"
      class="mb-12px"
      type="warning"
      :closable="false"
      show-icon
      title="原汇率记录不会被覆盖；保存后原记录停用，并新增一条可追溯的更正记录。"
    />
    <ElForm ref="formRef" class="grid grid-cols-3 gap-x-16px" :model="formData" :rules="rules" label-position="top">
      <ElFormItem
        v-for="field in formFields"
        :key="field.key"
        :class="{ 'col-span-3': field.type === 'textarea' }"
        :label="field.label"
        :prop="field.key"
      >
        <ElSelect
          v-if="field.type === 'select'"
          v-model="formData[field.key] as string"
          filterable
          :remote="Boolean(field.lookup)"
          :remote-method="remoteMethod(field)"
          placeholder="请选择"
        >
          <ElOption
            v-for="option in fieldOptions(field)"
            :key="option.value"
            :label="option.label"
            :value="option.value"
          />
        </ElSelect>
        <ElInputNumber
          v-else-if="field.type === 'number'"
          v-model="formData[field.key] as number"
          class="w-112px!"
          :min="0"
          :max="field.max ?? 999999"
          controls-position="right"
        />
        <ElDatePicker
          v-else-if="field.type === 'date'"
          v-model="formData[field.key] as string"
          class="w-full!"
          type="date"
          value-format="YYYY-MM-DD"
          placeholder="请选择日期"
        />
        <ElInput
          v-else
          v-model="formData[field.key] as string"
          :type="field.type === 'textarea' ? 'textarea' : 'text'"
          :rows="3"
          :placeholder="field.placeholder"
          :disabled="Boolean(editingId) && field.key === 'code'"
        />
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton @click="dialogVisible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="submit">{{ correctionMode ? '保存更正' : '保存' }}</ElButton>
    </template>
  </AppWindowDialog>
</template>
