<script setup lang="ts">
import { ref } from 'vue';
import { useGuidedFields } from '@/hooks/use-guided-start';
import type { StatementEditor } from '../use-statement-editor';
import TaskSelect from './task-select.vue';

/** 填写对账单：选任务，处理来源变化、业务员变化和失效产品 */
const props = defineProps<{ editor: StatementEditor }>();
const {
  mode,
  record,
  task,
  latest,
  fieldErrors,
  conflict,
  submitting,
  uncertain,
  formLocked,
  salespersonChanges,
  acknowledged,
  productLoading,
  productPage,
  productError,
  sourceChanged,
  invalidSelected,
  chooseTask,
  loadProducts,
  toggleProduct,
  compareLatest,
  acceptLatest
} = props.editor;

const taskSelect = ref<InstanceType<typeof TaskSelect>>();
useGuidedFields(
  [{ select: () => taskSelect.value?.select, filled: () => Boolean(task.value) }],
  () => mode.value === 'create'
);
</script>

<template>
  <ElForm v-if="mode === 'create' || record" label-position="top" class="form-grid" :disabled="formLocked">
    <ElFormItem label="生产任务单" required :error="fieldErrors.production_task_id">
      <TaskSelect ref="taskSelect" :model-value="task" :disabled="formLocked" @task="chooseTask" />
    </ElFormItem>
    <ElFormItem label="业务员">
      <ElInput :model-value="task?.salesperson.name || ''" aria-label="业务员" readonly />
    </ElFormItem>
    <ElFormItem label="开始时间">
      <ElInput :model-value="task?.task_order_date || ''" aria-label="开始时间" readonly />
    </ElFormItem>
    <ElFormItem label="结束时间">
      <ElInput :model-value="task?.task_delivery_date || ''" aria-label="结束时间" readonly />
    </ElFormItem>
    <ElFormItem label="结算类型">
      <ElInput model-value="人民币" aria-label="结算类型" readonly />
    </ElFormItem>
  </ElForm>
  <ElAlert
    v-if="salespersonChanges.length"
    title="当前任务业务员与既有对账快照不同。新建或更换来源将使用当前业务员，历史归属不变。"
    type="warning"
    :closable="false"
  >
    <ElCheckbox v-model="acknowledged" :disabled="submitting || uncertain">我已核对，按当前业务员继续</ElCheckbox>
  </ElAlert>
  <ElAlert v-if="productError" :title="productError" type="error" :closable="false">
    <ElButton
      :disabled="productLoading || formLocked"
      @click="loadProducts(sourceChanged ? 1 : productPage, sourceChanged)"
    >
      {{ sourceChanged ? '重新载入并核对' : '重试' }}
    </ElButton>
  </ElAlert>
  <ElAlert
    v-if="invalidSelected.length"
    :title="`已选产品中有 ${invalidSelected.length} 行已失效，请取消后再保存。`"
    type="warning"
    :closable="false"
  >
    <div v-for="row in invalidSelected" :key="row.id">
      {{ row.product_name_snapshot }}：{{ row.reason || '当前不可选' }}
      <ElButton
        link
        type="primary"
        :disabled="formLocked || productLoading"
        :aria-label="`取消失效产品${row.product_name_snapshot}`"
        @click="toggleProduct(row, false)"
      >
        取消选择
      </ElButton>
    </div>
  </ElAlert>
  <div v-if="conflict"><ElButton @click="compareLatest">查看最新版本并比较</ElButton></div>
  <section v-if="latest" class="flex-col gap-8px border-1 border-line rounded-8px border-solid p-12px">
    <strong class="font-600">
      服务器最新：{{ latest.number }} / {{ latest.task_number }} / {{ latest.salesperson.name }} /
      {{ latest.amount }} 元
    </strong>
    <p>{{ latest.blocked_reason || '当前输入已保留，请核对来源与金额。' }}</p>
    <div><ElButton :disabled="!latest.can_edit" @click="acceptLatest">已比较，保留输入继续修改</ElButton></div>
  </section>
</template>

<style scoped>
.form-grid {
  display: grid;
  grid-template-columns: 260px repeat(auto-fill, minmax(150px, 180px));
  gap: 0 16px;
}
</style>
