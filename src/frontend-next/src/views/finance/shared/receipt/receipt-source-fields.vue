<script setup lang="ts">
import { ref } from 'vue';
import { useGuidedFields } from '@/hooks/use-guided-start';
import type { FinanceSourceTask, FinanceStatement } from '@/types/financeStatements';
import ReceiptSourceSelect from './receipt-source-select.vue';

/** 生产任务单和对账单两个来源；空白打开时自动展开第一个，选完接着展开第二个 */
const props = defineProps<{
  task?: Pick<FinanceSourceTask, 'id' | 'task_number' | 'salesperson'>;
  statement: FinanceStatement | null;
  disabled: boolean;
  /** 带着对账单进来时不引导 */
  guided: boolean;
}>();
const emit = defineEmits<{ task: [value: FinanceSourceTask]; statement: [value: FinanceStatement] }>();
const taskSelect = ref<InstanceType<typeof ReceiptSourceSelect>>();
const statementSelect = ref<InstanceType<typeof ReceiptSourceSelect>>();

useGuidedFields(
  [
    { select: () => taskSelect.value?.select, filled: () => Boolean(props.task) },
    { select: () => statementSelect.value?.select, filled: () => Boolean(props.statement) }
  ],
  () => props.guided
);
</script>

<template>
  <div class="source-fields">
    <ElFormItem label="生产任务单" required>
      <ReceiptSourceSelect
        ref="taskSelect"
        mode="task"
        :selected-task="task"
        :disabled="disabled"
        @task="emit('task', $event)"
      />
    </ElFormItem>
    <ElFormItem label="所属对账单" required>
      <ReceiptSourceSelect
        ref="statementSelect"
        mode="statement"
        :task-id="task?.id"
        :selected-statement="statement"
        :disabled="disabled || !task"
        @statement="emit('statement', $event)"
      />
    </ElFormItem>
    <dl v-if="statement" class="flex-y-center flex-wrap gap-x-24px gap-y-4px pb-18px">
      <div class="flex gap-8px">
        <dt class="text-secondary">对账金额</dt>
        <dd class="tabular-nums">{{ statement.amount }} 元</dd>
      </div>
      <div class="flex gap-8px">
        <dt class="text-secondary">当前未付</dt>
        <dd class="font-600 tabular-nums">{{ statement.outstanding_amount }} 元</dd>
      </div>
    </dl>
  </div>
</template>

<style scoped>
.source-fields {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-end;
  gap: 0 16px;
}

.source-fields > :deep(.el-form-item) {
  width: 260px;
}
</style>
