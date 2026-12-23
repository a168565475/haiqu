<script setup lang="ts">
import { computed, ref } from 'vue';
import type { FormInstance, FormRules } from 'element-plus';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import RowActions from '@/components/list/row-actions.vue';
import StatusTag from '@/components/list/status-tag.vue';
import type { DictionaryItem, DictionaryType } from '@/types/referenceData';
import type { ItemManager } from '../use-item-manager';

const { manager } = defineProps<{
  manager: ItemManager;
  types: DictionaryType[];
  canAdd: boolean;
  canEdit: boolean;
}>();
const { itemManagerVisible, itemLoading, managedType, itemRows, itemDialogVisible, itemSaving, itemError } = manager;
const { itemEditing, itemForm, openCreateItem, openItemEditor, saveItem } = manager;
const { canItemAction, changeItemStatus, archiveItem } = manager;

const formRef = ref<FormInstance>();
const title = computed(() => (itemEditing.value ? '编辑字典项' : '新增字典项'));
const rules: FormRules = {
  dictionary_type: [{ required: true, message: '请选择字典类型', trigger: 'change' }],
  item_code: [
    { required: true, message: '请输入稳定编码', trigger: 'blur' },
    { pattern: /^[A-Z0-9_-]+$/, message: '编码只能使用大写字母、数字、下划线或短横线', trigger: 'blur' }
  ],
  display_name: [{ required: true, message: '请输入中文名称', trigger: 'blur' }]
};

function rowActions(row: DictionaryItem, canEdit: boolean) {
  const active = row.status === 'ACTIVE';
  return [
    { key: 'edit' as const, label: '编辑', show: canEdit },
    {
      key: 'status' as const,
      label: active ? '停用' : '启用',
      show: canItemAction(active ? 'deactivate' : 'activate')
    },
    { key: 'archive' as const, label: '归档', danger: true, divided: true, show: canItemAction('archive') }
  ].filter(action => action.show);
}

function handleAction(key: 'edit' | 'status' | 'archive', row: DictionaryItem) {
  const handlers = { edit: openItemEditor, status: changeItemStatus, archive: archiveItem };
  handlers[key](row);
}

async function submit() {
  if (await formRef.value?.validate().catch(() => false)) await saveItem();
}
</script>

<template>
  <AppWindowDialog v-model="itemManagerVisible" :title="`${managedType?.chinese_name ?? ''} · 字典项管理`" :width="800">
    <div class="mb-12px flex-y-center justify-between">
      <span class="text-secondary">停用项保留历史显示，新建业务不再可选。</span>
      <ElButton v-if="canAdd" type="primary" @click="openCreateItem(managedType)">新增字典项</ElButton>
    </div>
    <ElTable v-loading="itemLoading" :data="itemRows" row-key="id">
      <ElTableColumn prop="display_name" label="名称" min-width="140" show-overflow-tooltip />
      <ElTableColumn prop="item_code" label="编码" min-width="160" show-overflow-tooltip />
      <ElTableColumn label="状态" width="80">
        <template #default="{ row }">
          <StatusTag
            :tone="row.status === 'ACTIVE' ? 'done' : 'neutral'"
            :label="row.status === 'ACTIVE' ? '启用' : '停用'"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn prop="reference_count" label="引用" width="70" align="right" />
      <ElTableColumn label="操作" width="130" fixed="right">
        <template #default="{ row }">
          <RowActions
            :label="`${row.display_name}操作`"
            :actions="rowActions(row, canEdit)"
            @select="handleAction($event, row)"
          />
        </template>
      </ElTableColumn>
    </ElTable>
  </AppWindowDialog>

  <AppWindowDialog v-model="itemDialogVisible" :title="title" :width="680" destroy-on-close>
    <ElAlert v-if="itemError" class="mb-12px" :title="itemError" type="error" :closable="false" show-icon />
    <ElForm ref="formRef" class="grid grid-cols-3 gap-x-16px" :model="itemForm" :rules="rules" label-position="top">
      <ElFormItem label="字典类型" prop="dictionary_type">
        <ElSelect v-model="itemForm.dictionary_type" filterable :disabled="itemEditing" placeholder="请选择">
          <ElOption
            v-for="item in types"
            :key="item.id"
            :label="`${item.chinese_name} (${item.code})`"
            :value="item.id"
          />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="稳定编码" prop="item_code">
        <ElInput
          v-model="itemForm.item_code"
          :disabled="itemEditing"
          maxlength="100"
          @blur="itemForm.item_code = itemForm.item_code.toUpperCase()"
        />
      </ElFormItem>
      <ElFormItem label="中文名称" prop="display_name">
        <ElInput v-model="itemForm.display_name" maxlength="100" />
      </ElFormItem>
      <ElFormItem label="英文名称"><ElInput v-model="itemForm.english_name" maxlength="100" /></ElFormItem>
      <ElFormItem label="颜色"><ElInput v-model="itemForm.color" maxlength="30" /></ElFormItem>
      <ElFormItem label="排序">
        <ElInputNumber v-model="itemForm.sort_order" class="w-112px!" :min="0" :max="9999" controls-position="right" />
      </ElFormItem>
      <ElFormItem class="col-span-3" label="说明">
        <ElInput v-model="itemForm.description" type="textarea" :rows="3" maxlength="500" show-word-limit />
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton @click="itemDialogVisible = false">取消</ElButton>
      <ElButton type="primary" :loading="itemSaving" @click="submit">保存草稿</ElButton>
    </template>
  </AppWindowDialog>
</template>
