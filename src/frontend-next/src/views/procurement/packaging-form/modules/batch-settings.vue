<script setup lang="ts">
import { useTemplateRef } from 'vue';
import type { SelectInstance } from 'element-plus';
import { useGuidedFields } from '@/hooks/use-guided-start';
import type { PackagingPurchaseOptions } from '@/types/purchaseGroup';
import type { PurchaseBatchType } from '@/types/purchaseOrder';

/** 本批整体设置：选任务单、批次类型，以及一次填到所有明细的供应商和交期 */
const props = defineProps<{
  /** 从菜单打开的空白新建页，自动展开任务单下拉 */
  guided: boolean;
  tasks: Array<{ id: string; number: string }>;
  selectedTasks: string[];
  lockedTasks: Set<string>;
  loading: boolean;
  /** 已确认的批次不能再换任务 */
  tasksDisabled: boolean;
  suppliers: PackagingPurchaseOptions['suppliers'];
  supplierId: string | null;
  deliveryDate: string;
  editable: boolean;
  hasRows: boolean;
}>();
const batchType = defineModel<PurchaseBatchType>('batchType', { required: true });
const emit = defineEmits<{
  tasks: [ids: string[]];
  supplier: [id: string | null];
  delivery: [date: string | null];
}>();

const taskSelect = useTemplateRef<SelectInstance>('taskSelect');
useGuidedFields(
  [{ select: () => taskSelect.value, filled: () => props.selectedTasks.length > 0 }],
  () => props.guided && !props.loading && props.tasks.length > 0
);
</script>

<template>
  <div class="settings">
    <label>
      <span class="mb-4px block text-secondary">生产任务单</span>
      <ElSelect
        ref="taskSelect"
        :model-value="selectedTasks"
        multiple
        filterable
        collapse-tags
        collapse-tags-tooltip
        :max-collapse-tags="3"
        placeholder="选择生产任务单"
        aria-label="生产任务单"
        :loading="loading"
        :disabled="tasksDisabled"
        @change="emit('tasks', $event)"
      >
        <ElOption
          v-for="task in tasks"
          :key="task.id"
          :label="task.number"
          :value="task.id"
          :disabled="lockedTasks.has(task.id)"
        />
      </ElSelect>
    </label>
    <label>
      <span class="mb-4px block text-secondary">批次类型</span>
      <ElSelect v-model="batchType" aria-label="下单记录类型" :disabled="!editable">
        <ElOption value="NORMAL" label="正常采购" />
        <ElOption value="SUPPLEMENT" label="补料" />
      </ElSelect>
    </label>
    <label>
      <span class="mb-4px block text-secondary">统一供应商</span>
      <ElSelect
        :model-value="supplierId"
        filterable
        clearable
        :value-on-clear="null"
        placeholder="选择后填到全部明细"
        aria-label="统一供应商"
        :disabled="!editable || !hasRows"
        @change="emit('supplier', $event)"
      >
        <ElOption
          v-for="supplier in suppliers"
          :key="supplier.id"
          :label="supplier.supplier_name"
          :value="supplier.id"
        />
      </ElSelect>
    </label>
    <label>
      <span class="mb-4px block text-secondary">统一交期</span>
      <ElDatePicker
        :model-value="deliveryDate"
        type="date"
        value-format="YYYY-MM-DD"
        aria-label="统一交期"
        placeholder="选择后填到全部明细"
        :disabled="!editable || !hasRows"
        @update:model-value="emit('delivery', $event)"
      />
    </label>
  </div>
</template>

<style scoped lang="scss">
.settings {
  display: grid;
  grid-template-columns: minmax(0, 2fr) minmax(0, 0.8fr) minmax(0, 1.4fr) minmax(0, 1.2fr);
  gap: 12px 16px;

  :deep(.el-date-editor.el-input) {
    width: 100%;
  }
}
</style>
