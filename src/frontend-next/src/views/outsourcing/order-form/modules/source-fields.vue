<script setup lang="ts">
import { useTubeOrderFormContext } from '../form-context';

/** 给哪张任务单的哪些产品建单、计划哪天发出 */
const {
  orderName,
  tasks,
  taskId,
  products,
  productId,
  productPicker,
  selectedProductIds,
  sendDate,
  loading,
  locked,
  formLocked,
  canCreate,
  setTaskSelect,
  setProductSelect,
  highlightTaskMatch,
  requestChange,
  selectProducts
} = useTubeOrderFormContext();

function changeProduct(value: string | string[]) {
  if (productPicker.value) selectProducts(value as string[]);
  else requestChange('product', value);
}
</script>

<template>
  <section
    class="source-fields flex flex-none flex-wrap gap-x-16px gap-y-12px border-1 border-line rounded-8px border-solid bg-surface px-16px py-12px"
    aria-label="任务和产品"
  >
    <label class="w-224px flex-col gap-4px" title="生产任务单" @input="highlightTaskMatch">
      <span class="text-secondary">生产任务单</span>
      <ElSelect
        :ref="setTaskSelect"
        :model-value="taskId"
        :disabled="locked || !canCreate"
        :loading="loading"
        filterable
        clearable
        default-first-option
        aria-label="生产任务单"
        placeholder="选择生产任务单"
        :no-data-text="`暂无可建${orderName}的生产任务`"
        @update:model-value="requestChange('task', $event)"
      >
        <ElOption v-for="item in tasks" :key="item.id" :label="item.task_number" :value="item.id" />
      </ElSelect>
    </label>
    <label class="w-320px flex-col gap-4px" title="产品">
      <span class="text-secondary">产品</span>
      <ElSelect
        :ref="setProductSelect"
        :multiple="productPicker"
        :model-value="productPicker ? selectedProductIds : productId"
        :disabled="!taskId || (productPicker ? formLocked : locked) || !canCreate"
        filterable
        clearable
        aria-label="产品"
        placeholder="选择产品，可多选"
        popper-class="outsourcing-product-options"
        @update:model-value="changeProduct"
      >
        <template #tag="{ data }">
          <span
            v-if="data.length"
            class="min-w-0 truncate"
            :title="data.length === 1 ? String(data[0]?.currentLabel ?? '') : undefined"
          >
            {{ data.length === 1 ? data[0]?.currentLabel : `已选 ${data.length} 项` }}
          </span>
        </template>
        <ElOption v-for="item in products" :key="item.id" :label="item.label" :value="item.id">
          <span>{{ item.label }}</span>
          <small class="option-details">
            <span>规格 {{ item.specification_display || item.specification || '—' }}</span>
            <span>材质 {{ item.material || '—' }}</span>
          </small>
        </ElOption>
      </ElSelect>
    </label>
    <label class="w-168px flex-col gap-4px" title="计划发出日期">
      <span class="text-secondary">计划发出日期</span>
      <ElDatePicker
        v-model="sendDate"
        class="w-full!"
        :disabled="locked || !canCreate"
        aria-label="计划发出日期"
        type="date"
        format="YYYY-MM-DD"
        value-format="YYYY-MM-DD"
        placeholder="计划发出日期"
      />
    </label>
  </section>
</template>

<style scoped lang="scss">
.source-fields :deep(.el-select__selection) {
  flex-wrap: nowrap;
  margin-left: 0;
}
</style>

<!-- 下拉面板挂在 body 上，scoped 样式管不到 -->
<style lang="scss">
.outsourcing-product-options {
  .el-select-dropdown__item {
    height: auto;
    max-width: min(480px, calc(100vw - 24px));
    padding-block: 6px;
    line-height: 18px;
    overflow-wrap: anywhere;
    white-space: normal;
  }

  .option-details {
    display: flex;
    flex-wrap: wrap;
    gap: 0 12px;
    color: var(--erp-color-text-secondary);
    font-size: 12px;
    font-weight: normal;
  }
}
</style>
