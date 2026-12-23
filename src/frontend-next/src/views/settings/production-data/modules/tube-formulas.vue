<script setup lang="ts">
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import ListPage from '@/components/list/list-page.vue';
import FactList from '@/components/page/fact-list.vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { TubeCalculationFormula } from '@/types/tubeFormulas';
import { formulaGroups, useTubeFormulas } from '../use-tube-formulas';

const props = defineProps<{ canEdit: boolean }>();
const {
  records,
  loading,
  loadError,
  openingId,
  dialogVisible,
  saving,
  saveError,
  form,
  editingGroup,
  canClose,
  loadRecords,
  openEdit,
  save
} = useTubeFormulas(props);

const groupLabel = (row: TubeCalculationFormula) =>
  formulaGroups.find(group => group.key === row.group_key)?.label ?? '';
const formulaFacts = (row: TubeCalculationFormula) => [
  { label: '喷塑单支面积（㎡）', value: row.area_expression },
  { label: '单支重量（kg）', value: row.weight_expression }
];

function beforeClose(done: () => void) {
  if (!saving.value) done();
}

useUnsavedChanges(() => dialogVisible.value || saving.value);
defineExpose({ canClose });
</script>

<template>
  <ListPage title="计算公式" data-testid="tube-formula-settings">
    <template #actions>
      <ElButton :loading="loading" :disabled="Boolean(openingId) || dialogVisible" @click="loadRecords">刷新</ElButton>
    </template>
    <template #notice>
      <p class="text-secondary">
        所有尺寸使用毫米（mm），管材长度取切割长度。喷塑面积单位为㎡，重量单位为 kg，公式不乘数量。
      </p>
      <p class="text-secondary">同组形状共用公式。保存后用于后续新计算，已有 BOM 不批量回算。</p>
      <ElAlert v-if="loadError" :title="loadError" type="error" :closable="false" show-icon />
    </template>
    <div v-loading="loading" class="min-h-0 flex-col flex-1 gap-12px overflow-y-auto px-20px pb-16px">
      <PagePanel
        v-for="row in records"
        :key="row.id"
        class="formula-row"
        :title="groupLabel(row)"
        :data-group="row.group_key"
      >
        <template v-if="canEdit" #actions>
          <ElButton
            size="small"
            type="primary"
            plain
            :loading="openingId === row.id"
            :disabled="Boolean(openingId) || saving"
            @click="openEdit(row)"
          >
            编辑
          </ElButton>
        </template>
        <FactList :facts="formulaFacts(row)" :label-width="136" />
      </PagePanel>
      <p v-if="!loading && !loadError && !records.length" class="py-48px text-center text-secondary">暂无计算公式</p>
    </div>
    <AppWindowDialog
      v-model="dialogVisible"
      :title="`编辑${editingGroup?.label || ''}公式`"
      :width="760"
      destroy-on-close
      :close-on-click-modal="!saving"
      :close-on-press-escape="!saving"
      :before-close="beforeClose"
    >
      <p class="pb-12px text-secondary">
        可用变量：{{ editingGroup?.variables }}（单位均为 mm）。支持数字、括号和加减乘除；乘除可使用 * / 或 ×
        ÷。数量不参与单支计算。
      </p>
      <ElForm label-position="top" @submit.prevent>
        <ElFormItem label="喷塑单支面积公式（㎡）" required>
          <ElInput
            v-model="form.area_expression"
            type="textarea"
            :rows="3"
            maxlength="500"
            show-word-limit
            :disabled="saving"
            aria-label="喷塑单支面积公式"
          />
        </ElFormItem>
        <ElFormItem label="单支重量公式（kg）" required>
          <ElInput
            v-model="form.weight_expression"
            type="textarea"
            :rows="3"
            maxlength="500"
            show-word-limit
            :disabled="saving"
            aria-label="单支重量公式"
          />
        </ElFormItem>
      </ElForm>
      <ElAlert v-if="saveError" :title="saveError" type="error" :closable="false" show-icon />
      <template #footer>
        <ElButton :disabled="saving" @click="dialogVisible = false">取消</ElButton>
        <ElButton type="primary" :loading="saving" @click="save">保存公式</ElButton>
      </template>
    </AppWindowDialog>
  </ListPage>
</template>
