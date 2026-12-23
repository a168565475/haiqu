<script setup lang="ts">
import { ref } from 'vue';
import type { FormInstance, FormRules } from 'element-plus';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { TypeEditor } from '../use-type-editor';

const { editor } = defineProps<{ editor: TypeEditor }>();
const { typeDialogVisible, typeSaving, typeError, typeForm, saveType } = editor;
const { sortDialogVisible, sortSaving, sortError, sortRows, saveSortOrder } = editor;

const formRef = ref<FormInstance>();
const rules: FormRules = {
  chinese_name: [{ required: true, message: '请输入中文名称', trigger: 'blur' }],
  english_name: [{ required: true, message: '请输入英文名称', trigger: 'blur' }],
  group_code: [{ required: true, message: '请输入配置分组', trigger: 'blur' }]
};

async function submit() {
  if (await formRef.value?.validate().catch(() => false)) await saveType();
}
</script>

<template>
  <AppWindowDialog v-model="typeDialogVisible" title="编辑字典类型" :width="640" destroy-on-close>
    <ElAlert v-if="typeError" class="mb-12px" :title="typeError" type="error" :closable="false" show-icon />
    <p class="mb-12px text-secondary">编码 {{ typeForm.code }}，不能修改。保存后还要发布才生效。</p>
    <ElForm ref="formRef" class="grid grid-cols-3 gap-x-16px" :model="typeForm" :rules="rules" label-position="top">
      <ElFormItem label="中文名称" prop="chinese_name">
        <ElInput v-model="typeForm.chinese_name" maxlength="100" />
      </ElFormItem>
      <ElFormItem label="英文名称" prop="english_name">
        <ElInput v-model="typeForm.english_name" maxlength="100" />
      </ElFormItem>
      <ElFormItem label="配置分组" prop="group_code">
        <ElInput v-model="typeForm.group_code" maxlength="50" />
      </ElFormItem>
      <ElFormItem label="排序">
        <ElInputNumber v-model="typeForm.sort_order" class="w-112px!" :min="0" :max="9999" controls-position="right" />
      </ElFormItem>
      <ElFormItem class="col-span-3" label="说明">
        <ElInput v-model="typeForm.description" type="textarea" :rows="3" maxlength="500" show-word-limit />
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton @click="typeDialogVisible = false">取消</ElButton>
      <ElButton type="primary" :loading="typeSaving" @click="submit">保存草稿</ElButton>
    </template>
  </AppWindowDialog>

  <AppWindowDialog v-model="sortDialogVisible" title="批量排序" :width="480" destroy-on-close>
    <ElAlert v-if="sortError" class="mb-12px" :title="sortError" type="error" :closable="false" show-icon />
    <p class="mb-8px text-secondary">数字越小越靠前，保存后需发布才会对业务页面生效。</p>
    <div v-for="row in sortRows" :key="row.id" class="sort-row flex-y-center justify-between py-6px">
      <span>{{ row.name }}</span>
      <ElInputNumber v-model="row.sortOrder" class="w-112px!" :min="0" :max="9999" controls-position="right" />
    </div>
    <template #footer>
      <ElButton @click="sortDialogVisible = false">取消</ElButton>
      <ElButton type="primary" :loading="sortSaving" @click="saveSortOrder">保存排序</ElButton>
    </template>
  </AppWindowDialog>
</template>
