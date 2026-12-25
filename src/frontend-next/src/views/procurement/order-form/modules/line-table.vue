<script setup lang="ts">
import { computed, markRaw } from 'vue';
import { purchaseMaterialColor, purchaseMaterialName } from '../../purchaseMaterialDisplay';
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

/** 打样采购明细。每个可编辑格是独立组件，输入时只更新自己这一格 */
const { sourceLoading, sourceError, source, lines, selectedSampleId } = useOrderFormContext();

// 表格只需观察行的增减和顺序，格内仍绑定原来的响应式明细。
const gridRows = computed(() => markRaw(lines.value.slice()));
const emptyText = computed(() => (selectedSampleId.value ? '暂无可采购的样品需求' : '请先选择打样单'));
</script>

<template>
  <div class="grid-frame">
    <ElTable
      v-loading="sourceLoading"
      :data="gridRows"
      :row-key="purchaseLineKey"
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
      <ElTableColumn label="材质" width="72" show-overflow-tooltip>
        <template #default="{ row }">{{ row.material || row.raw_material || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="规格" min-width="112">
        <template #default="{ row }"><SpecificationCell :line="asLine(row)" /></template>
      </ElTableColumn>
      <ElTableColumn label="颜色" min-width="88" show-overflow-tooltip>
        <template #default="{ row }">
          {{ purchaseMaterialColor(row, row.product_color) }}
        </template>
      </ElTableColumn>
      <ElTableColumn label="需求 / 仓库可供" width="116">
        <template #default="{ row }"><SampleDemandCell :line="asLine(row)" /></template>
      </ElTableColumn>
      <ElTableColumn label="待采购量" width="96" align="right">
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
        <div class="py-32px leading-24px">
          <strong class="text-15px font-600">{{ emptyText }}</strong>
          <p v-if="sourceError" class="text-secondary">{{ sourceError }}</p>
        </div>
      </template>
    </ElTable>
  </div>
  <p v-if="source?.notes" class="flex-none border-t-1 border-line border-solid px-16px py-8px">
    仓库备注：{{ source.notes }}
  </p>
  <LineStatus />
</template>

<style scoped lang="scss">
.grid-frame {
  min-height: 0;
  flex: 1;
  border-top: 1px solid var(--erp-color-border);
}

.line-table {
  :deep(.el-table__body td.el-table__cell) {
    height: 44px;
  }

  :deep(.cell) {
    padding: 0 8px;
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
