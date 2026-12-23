<script setup lang="ts">
import { computed } from 'vue';
import { Refresh } from '@element-plus/icons-vue';
import OutsourcingFactoryOptionLabel from '@/components/outsourcing/OutsourcingFactoryOptionLabel.vue';
import { useTubeOrderFormContext } from '../form-context';

/** 明细标题，以及对整单生效的加工厂和回货日期 */
const {
  entry,
  pending,
  locked,
  canCreate,
  product,
  combined,
  fabricPlan,
  selectedProductQuantity,
  materialRows,
  activeMaterial,
  sharedFactory,
  sharedDate,
  commonFactories,
  setReturnDateField,
  applyDefaultFactory,
  applyDefaultDate,
  productSourceErrors,
  printPieceChoices,
  openPieceDialog,
  refreshPlanSources
} = useTubeOrderFormContext();

const disabled = computed(() => locked.value || !canCreate.value);
/** 只有旧请求带了五金或辅料时才有第二张表 */
const tabs = computed(() => {
  if (combined.value || !materialRows.value.length) return [];
  return [
    { key: 'tube' as const, label: entry.categoryName, controls: 'tube-items' },
    {
      key: 'hardware' as const,
      label: `${entry.materialName} ${materialRows.value.length}`,
      controls: 'hardware-items'
    }
  ];
});
</script>

<template>
  <header class="min-h-48px flex flex-none flex-wrap items-center gap-x-12px gap-y-8px px-16px py-8px">
    <div class="plan-title flex flex-wrap items-center gap-x-12px gap-y-4px">
      <h2 class="text-15px font-600 leading-24px">委外计划明细</h2>
      <span v-if="fabricPlan" class="text-secondary">所选成品 {{ selectedProductQuantity }}</span>
      <div v-if="tabs.length" class="flex gap-4px" role="tablist" aria-label="外发材料分类">
        <button
          v-for="tab in tabs"
          :key="tab.key"
          type="button"
          role="tab"
          class="material-tab"
          :aria-selected="activeMaterial === tab.key"
          :aria-controls="tab.controls"
          @click="activeMaterial = tab.key"
        >
          {{ tab.label }}
        </button>
      </div>
      <span v-if="!entry.printEntry" class="text-secondary">填写计划数量并选择加工厂；空白或0不纳入本单</span>
    </div>
    <div class="plan-defaults ml-auto flex flex-wrap items-center gap-12px">
      <label class="flex-y-center gap-8px" title="统一加工厂">
        <span class="whitespace-nowrap text-secondary">统一加工厂</span>
        <ElSelect
          class="w-160px!"
          :model-value="sharedFactory"
          :disabled="disabled || !commonFactories.length"
          aria-label="统一加工厂"
          placeholder="选择加工厂"
          filterable
          clearable
          @update:model-value="applyDefaultFactory"
        >
          <ElOption v-for="factory in commonFactories" :key="factory.id" :value="factory.id" :label="factory.name">
            <OutsourcingFactoryOptionLabel :factory="factory" />
          </ElOption>
        </ElSelect>
      </label>
      <label :ref="setReturnDateField" class="flex-y-center gap-8px" title="统一预计回货日期">
        <span class="whitespace-nowrap text-secondary">统一预计回货日期</span>
        <ElDatePicker
          class="w-140px!"
          :model-value="sharedDate"
          :disabled="disabled"
          aria-label="统一预计回货日期"
          type="date"
          format="YYYY-MM-DD"
          value-format="YYYY-MM-DD"
          placeholder="选择日期"
          @update:model-value="applyDefaultDate"
        />
      </label>
      <div class="flex gap-8px">
        <ElButton
          v-if="entry.printEntry && !pending"
          type="primary"
          plain
          :disabled="disabled || productSourceErrors.size > 0 || !printPieceChoices.length"
          @click="openPieceDialog"
        >
          选择裁片
        </ElButton>
        <ElButton class="ml-0!" :icon="Refresh" :disabled="locked || !product" @click="refreshPlanSources()">
          刷新BOM
        </ElButton>
      </div>
    </div>
  </header>
</template>

<style scoped lang="scss">
.material-tab {
  height: 28px;
  padding: 0 8px;
  border: 0;
  border-bottom: 2px solid transparent;
  color: var(--erp-color-text-secondary);
  background: transparent;
  font: inherit;
  cursor: pointer;

  &[aria-selected='true'] {
    border-bottom-color: var(--erp-color-brand);
    color: var(--erp-color-brand);
    font-weight: 600;
  }
}
</style>
