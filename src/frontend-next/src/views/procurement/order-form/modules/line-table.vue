<script setup lang="ts">
import { computed, markRaw } from 'vue';
import { purchaseMaterialColor, purchaseMaterialName } from '../../purchaseMaterialDisplay';
import PurchaseSectionPicker from '../../PurchaseSectionPicker.vue';
import { useOrderFormContext } from '../form-context';
import { asLine, purchaseLineKey } from '../group-lines';
import AmountCell from './cells/amount-cell.vue';
import DeliveryCell from './cells/delivery-cell.vue';
import PriceCell from './cells/price-cell.vue';
import QuantityCell from './cells/quantity-cell.vue';
import RemainingCell from './cells/remaining-cell.vue';
import SampleDemandCell from './cells/sample-demand-cell.vue';
import SpecificationCell from './cells/specification-cell.vue';
import SupplierCell from './cells/supplier-cell.vue';
import LineStatus from './line-status.vue';

/** 采购明细表格。每个可编辑格是独立组件，输入时只更新自己这一格 */
const {
  isBatchMode,
  isSampleSource,
  sourceLoading,
  sourceError,
  source,
  lines,
  allLines,
  selectedTaskId,
  selectedBomId,
  selectedSections,
  awaitingSection,
  sectionCounts,
  sectionPickerOpen,
  savedSupplierOrders,
  lastSupplierBatch,
  applySections,
  draftCellClass
} = useOrderFormContext();

// 表格只需观察行的增减和顺序，格内仍绑定原来的响应式明细。
const gridRows = computed(() => markRaw(lines.value.slice()));

const remainingLabel = computed(() => {
  if (isBatchMode.value) return '剩余采购量';
  return isSampleSource.value ? '待采购量' : '建议采购量';
});

const emptyText = computed(() => {
  if (awaitingSection.value) return '请选择本次采购的分区';
  if (selectedSections.value && allLines.value.length) return '已选分区暂无待填材料，可重新选择分区';
  if (isBatchMode.value && (lastSupplierBatch.value || savedSupplierOrders.value.length)) return '当前列表已买足';
  if (isSampleSource.value) return '暂无可采购的样品需求';
  if (!selectedTaskId.value) return '请先选择采购来源';
  return selectedBomId.value ? '所选 BOM 暂无明细' : '请选择本次采购的产品 BOM';
});
const emptyNote = computed(() => {
  const listFinished =
    awaitingSection.value ||
    (selectedSections.value && allLines.value.length) ||
    (isBatchMode.value && (lastSupplierBatch.value || savedSupplierOrders.value.length));
  return listFinished ? '' : sourceError.value || '选择生产订单或打样单后加载对应采购需求';
});
</script>

<template>
  <div class="grid-frame">
    <PurchaseSectionPicker
      v-if="sectionPickerOpen"
      :sections="sectionCounts"
      :selected="selectedSections"
      :has-saved-orders="savedSupplierOrders.length > 0"
      @cancel="sectionPickerOpen = false"
      @apply="applySections"
    />
    <ElTable
      v-loading="sourceLoading"
      :inert="sectionPickerOpen"
      :data="gridRows"
      :row-key="purchaseLineKey"
      :cell-class-name="draftCellClass"
      height="100%"
      class="line-table"
      data-testid="purchase-lines"
    >
      <ElTableColumn type="index" label="序号" width="44" align="center" fixed />
      <ElTableColumn label="物料" min-width="148" fixed>
        <template #default="{ row }">
          <strong class="block truncate font-500" :title="purchaseMaterialName(row)">
            {{ purchaseMaterialName(row) }}
          </strong>
          <span class="block truncate text-12px text-secondary leading-16px">{{ row.category || '未分类' }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn v-if="isSampleSource" label="材质" width="72" show-overflow-tooltip>
        <template #default="{ row }">{{ row.material || row.raw_material || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="规格" min-width="112">
        <template #default="{ row }"><SpecificationCell :line="asLine(row)" /></template>
      </ElTableColumn>
      <ElTableColumn label="颜色" min-width="88" show-overflow-tooltip>
        <template #default="{ row }">
          {{ row.material_color || purchaseMaterialColor(row, isSampleSource ? row.product_color : undefined) }}
        </template>
      </ElTableColumn>
      <ElTableColumn v-if="isSampleSource" label="需求 / 仓库可供" width="116">
        <template #default="{ row }"><SampleDemandCell :line="asLine(row)" /></template>
      </ElTableColumn>
      <ElTableColumn :label="remainingLabel" width="96" align="right">
        <template #default="{ row }"><RemainingCell :line="asLine(row)" /></template>
      </ElTableColumn>
      <ElTableColumn label="供应商" min-width="152" class-name="is-editable">
        <template #default="{ row, $index }"><SupplierCell :line="asLine(row)" :index="$index" /></template>
      </ElTableColumn>
      <ElTableColumn label="采购交期" width="132" class-name="is-editable">
        <template #default="{ row, $index }"><DeliveryCell :line="asLine(row)" :index="$index" /></template>
      </ElTableColumn>
      <ElTableColumn label="实际采购数量" width="140" class-name="is-editable">
        <template #default="{ row, $index }"><QuantityCell :line="asLine(row)" :index="$index" /></template>
      </ElTableColumn>
      <ElTableColumn label="采购单价" width="172" class-name="is-editable">
        <template #default="{ row, $index }"><PriceCell :line="asLine(row)" :index="$index" /></template>
      </ElTableColumn>
      <ElTableColumn label="采购金额（元）" width="112" align="right">
        <template #default="{ row }"><AmountCell :line="asLine(row)" /></template>
      </ElTableColumn>
      <template #empty>
        <div v-if="!sectionPickerOpen" class="py-32px leading-24px">
          <strong class="text-15px font-600">{{ emptyText }}</strong>
          <p v-if="emptyNote" class="text-secondary">{{ emptyNote }}</p>
        </div>
      </template>
    </ElTable>
  </div>
  <p v-if="isSampleSource && source?.notes" class="flex-none border-t-1 border-line border-solid px-16px py-8px">
    仓库备注：{{ source.notes }}
  </p>
  <LineStatus />
</template>

<style scoped lang="scss">
// 分区选择只盖住表格，不挡住上面的步骤和返回
.grid-frame {
  position: relative;
  min-height: 0;
  flex: 1;
  isolation: isolate;
  border-top: 1px solid var(--erp-color-border);
}

.line-table {
  :deep(.el-table__body td.el-table__cell) {
    height: 44px;
  }

  :deep(.cell) {
    padding: 0 8px;
  }

  // 智能体填的格子，改过就没有底色
  :deep(td.is-assistant-filled.el-table__cell) {
    --el-table-row-hover-bg-color: var(--erp-color-warning-soft);

    background: var(--erp-color-warning-soft);
  }

  :deep(.is-editable .cell) {
    padding: 0 4px;
  }

  :deep(.el-input-group__append) {
    padding: 0 6px;
    font-size: 12px;
  }

  :deep(.is-editable .el-input__wrapper),
  :deep(.is-editable .el-select__wrapper) {
    padding-right: 8px;
    padding-left: 8px;
  }
}
</style>
