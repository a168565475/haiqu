<script setup lang="ts">
import { useTemplateRef } from 'vue';
import type { SelectInstance } from 'element-plus';
import { useGuidedFields } from '@/hooks/use-guided-start';
import { injectReportForm } from '../use-report-form';

/** 报工范围：编辑时只能改生产日期 */
const { form, context, scheme, scheduleProduct, craftOptions, isEdit, reporterName, loading } = injectReportForm();

const productSelect = useTemplateRef<SelectInstance>('productSelect');
const workshopSelect = useTemplateRef<SelectInstance>('workshopSelect');
const craftSelect = useTemplateRef<SelectInstance>('craftSelect');
useGuidedFields(
  [
    { select: () => productSelect.value, filled: () => Boolean(form.scheduleProductId) },
    { select: () => workshopSelect.value, filled: () => Boolean(form.workshopId) },
    { select: () => craftSelect.value, filled: () => Boolean(form.craftId) }
  ],
  () => !isEdit.value && !loading.value && Boolean(context.value)
);
</script>

<template>
  <ElForm label-position="top" class="field-grid scope-fields">
    <ElFormItem label="生产日期" required>
      <ElDatePicker v-model="form.productionDate" aria-label="生产日期" type="date" value-format="YYYY-MM-DD" />
    </ElFormItem>
    <ElFormItem v-if="!scheme?.task_member_ids?.length" label="所属产品" class="product-field" required>
      <ElSelect
        ref="productSelect"
        v-model="form.scheduleProductId"
        aria-label="所属产品"
        filterable
        :disabled="isEdit"
      >
        <ElOption
          v-for="item in context?.schedule_products || []"
          :key="item.id"
          :label="`${item.product_number} · ${item.product_name}`"
          :value="item.id"
        />
      </ElSelect>
    </ElFormItem>
    <ElFormItem label="生产任务单">
      <span v-if="scheme?.task_member_ids?.length" class="truncate">
        {{ scheme.production_task.task_number }} · 整单报工
      </span>
      <span v-else class="truncate">{{ scheduleProduct?.task_number || '—' }}</span>
    </ElFormItem>
    <ElFormItem label="所属车间" required>
      <ElSelect ref="workshopSelect" v-model="form.workshopId" aria-label="所属车间" :disabled="isEdit">
        <ElOption v-for="item in context?.workshops || []" :key="item.id" :label="item.name" :value="item.id" />
      </ElSelect>
    </ElFormItem>
    <ElFormItem label="所属工艺" required>
      <ElSelect ref="craftSelect" v-model="form.craftId" aria-label="所属工艺" :disabled="isEdit">
        <ElOption v-for="item in craftOptions" :key="item.id" :label="item.name" :value="item.id" />
      </ElSelect>
    </ElFormItem>
    <ElFormItem label="报工负责人">
      <span class="truncate">{{ reporterName || '—' }}</span>
    </ElFormItem>
  </ElForm>
</template>

<style scoped lang="scss">
.scope-fields .el-form-item {
  margin-bottom: 0;
}

/* 六项排在一行，产品名称较长，多占一些 */
@media (width >= 1280px) {
  .scope-fields {
    display: flex;

    .el-form-item {
      min-width: 0;
      flex: 1;
    }

    .product-field {
      flex: 1.6;
    }
  }
}
</style>
