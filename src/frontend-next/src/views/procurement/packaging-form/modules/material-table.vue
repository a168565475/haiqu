<script setup lang="ts">
import { compactDecimal } from '@/utils/compactDecimal';
import { formatQuantity } from '@/utils/format';
import { materialAttributeText } from '@/utils/materialAttributes';
import RowActions from '@/components/list/row-actions.vue';
import type { RowAction } from '@/components/list/row-action';
import type { PackagingPurchaseOptions } from '@/types/purchaseGroup';
import PackagingPrintFiles from '../../PackagingPrintFiles.vue';
import PurchaseQuantitySources from '../../PurchaseQuantitySources.vue';
import type { PackagingLine } from '../../packagingPurchaseRows';
import {
  purchaseMaterialColor,
  purchaseMaterialName,
  purchaseMaterialSpecification
} from '../../purchaseMaterialDisplay';
import { amountText, changePriceMode, commonValue, extraAttributes, updateTerms } from '../packaging-lines';
import type { CommercialField, PackagingRow } from '../packaging-lines';
import type { RequirementOperation } from '../use-packaging-form';
import QuantityCell from './quantity-cell.vue';

const props = defineProps<{
  rows: PackagingRow[];
  suppliers: PackagingPurchaseOptions['suppliers'];
  emptyText: string;
  canEditRow: (row: PackagingLine) => boolean;
  taskQuantity: (members: PackagingLine[]) => string;
  /** 按整单计价的明细各自分到的钱 */
  wholeShares: Map<string, string>;
  selectedPrintFiles: (members: PackagingLine[]) => File[];
}>();
const emit = defineEmits<{
  quantity: [members: PackagingLine[], value: string];
  printFiles: [members: PackagingLine[], files: File[]];
  requirement: [operation: RequirementOperation, members: PackagingLine[]];
}>();

const asRow = (row: unknown) => row as PackagingRow;
const snapshot = (row: PackagingRow) => row.source.source_snapshot;
const termPlaceholder = (row: PackagingRow, field: CommercialField, text: string) =>
  commonValue(row.members, field) === undefined ? '已分别填写' : text;

type ActionKey = `${'adjust' | 'skip'}:${number}`;
/** 合并了多张任务单的行，每张任务单分别调整 */
function requirementActions(row: PackagingRow): Array<RowAction<ActionKey>> {
  const disabled = !props.canEditRow(row);
  return row.tasks.flatMap((task, index) => {
    const prefix = row.tasks.length > 1 ? `${task.number} · ` : '';
    return [
      { key: `adjust:${index}` as const, label: `${prefix}调整包材`, disabled },
      { key: `skip:${index}` as const, label: `${prefix}无需采购`, disabled }
    ];
  });
}
function selectRequirement(row: PackagingRow, key: ActionKey) {
  const [operation, index] = key.split(':');
  emit('requirement', operation as RequirementOperation, row.tasks[Number(index)].members);
}
</script>

<template>
  <!-- 表格自己上下滚动，横向滚动条和表头始终可见 -->
  <ElTable
    :data="rows"
    row-key="purchase_group_line_id"
    max-height="calc(100vh - 330px)"
    class="packaging-lines"
    data-testid="packaging-material-table"
  >
    <ElTableColumn label="生产任务单号" width="136" fixed="left">
      <template #default="{ row }">
        <strong class="block font-500">{{ row.task_number }}</strong>
        <span class="block text-12px text-secondary">{{ snapshot(asRow(row)).product_name_snapshot }}</span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="物料信息" min-width="176">
      <template #default="{ row }">
        <strong class="material-name block font-500" :title="materialAttributeText(snapshot(asRow(row)))">
          {{ purchaseMaterialName(snapshot(asRow(row)), row.material_name) }}
        </strong>
        <span
          v-for="attribute in extraAttributes(asRow(row))"
          :key="attribute.label"
          class="block text-12px text-secondary"
        >
          {{ attribute.label }}：{{ attribute.value }}
        </span>
      </template>
    </ElTableColumn>
    <ElTableColumn label="规格" min-width="116">
      <template #default="{ row }">{{ purchaseMaterialSpecification(snapshot(asRow(row))) }}</template>
    </ElTableColumn>
    <ElTableColumn label="颜色" min-width="72">
      <template #default="{ row }">{{ purchaseMaterialColor(snapshot(asRow(row))) }}</template>
    </ElTableColumn>
    <ElTableColumn label="需求量" width="92" align="right">
      <template #default="{ row }">
        {{ formatQuantity(row.source.required_quantity, row.source.source_unit_text) }}
      </template>
    </ElTableColumn>
    <ElTableColumn label="已采购" width="80" align="right">
      <template #default="{ row }">{{ compactDecimal(row.source.purchased_quantity) }}</template>
    </ElTableColumn>
    <ElTableColumn label="剩余采购量" width="92" align="right">
      <template #default="{ row }">
        <PurchaseQuantitySources
          v-if="(snapshot(asRow(row)).source_contributions?.length ?? 0) > 1"
          :contributions="snapshot(asRow(row)).source_contributions!"
        >
          {{ compactDecimal(row.source.remaining_purchase_quantity, '待核对') }}
        </PurchaseQuantitySources>
        <template v-else>{{ compactDecimal(row.source.remaining_purchase_quantity, '待核对') }}</template>
      </template>
    </ElTableColumn>
    <ElTableColumn label="供应商" min-width="160">
      <template #default="{ row }">
        <ElSelect
          :model-value="commonValue(asRow(row).members, 'supplier_id')"
          filterable
          clearable
          :value-on-clear="null"
          aria-label="供应商"
          :placeholder="termPlaceholder(asRow(row), 'supplier_id', '选择包材供应商')"
          :disabled="!canEditRow(asRow(row))"
          @update:model-value="updateTerms(asRow(row).members, 'supplier_id', $event)"
        >
          <ElOption
            v-for="supplier in suppliers"
            :key="supplier.id"
            :label="supplier.supplier_name"
            :value="supplier.id"
          />
        </ElSelect>
      </template>
    </ElTableColumn>
    <ElTableColumn label="采购交期" width="144">
      <template #default="{ row }">
        <ElDatePicker
          :model-value="commonValue(asRow(row).members, 'delivery_date') || ''"
          type="date"
          value-format="YYYY-MM-DD"
          aria-label="采购交期"
          :placeholder="termPlaceholder(asRow(row), 'delivery_date', '选择交期')"
          :disabled="!canEditRow(asRow(row))"
          @update:model-value="updateTerms(asRow(row).members, 'delivery_date', $event)"
        />
      </template>
    </ElTableColumn>
    <ElTableColumn label="实际采购数量" width="124">
      <template #default="{ row }">
        <QuantityCell
          :row="asRow(row)"
          :editable="canEditRow(asRow(row))"
          :task-quantity="taskQuantity"
          @change="(members, value) => emit('quantity', members, value)"
        />
      </template>
    </ElTableColumn>
    <ElTableColumn label="采购单价" width="212">
      <template #default="{ row }">
        <div class="flex gap-6px">
          <ElSelect
            class="shrink-0 w-88px!"
            :model-value="row.whole_order ? 'whole' : 'unit'"
            aria-label="计价方式"
            :disabled="!canEditRow(asRow(row))"
            @update:model-value="changePriceMode(asRow(row).members, $event === 'whole')"
          >
            <ElOption label="按数量" value="unit" />
            <ElOption label="按整单" value="whole" />
          </ElSelect>
          <ElInput
            v-if="row.whole_order"
            :model-value="commonValue(asRow(row).members, 'whole_total') || ''"
            inputmode="decimal"
            maxlength="24"
            aria-label="整单价"
            placeholder="整单总价"
            :disabled="!canEditRow(asRow(row))"
            @update:model-value="updateTerms(asRow(row).members, 'whole_total', $event)"
          />
          <ElInput
            v-else
            :model-value="commonValue(asRow(row).members, 'unit_price') || ''"
            inputmode="decimal"
            maxlength="24"
            aria-label="采购单价"
            :placeholder="termPlaceholder(asRow(row), 'unit_price', '请输入')"
            :disabled="!canEditRow(asRow(row))"
            @update:model-value="updateTerms(asRow(row).members, 'unit_price', $event)"
          />
        </div>
      </template>
    </ElTableColumn>
    <ElTableColumn label="采购金额（元）" width="116" align="right">
      <template #default="{ row }">
        <strong class="line-amount font-500">{{ amountText(asRow(row).members, wholeShares) }}</strong>
      </template>
    </ElTableColumn>
    <ElTableColumn label="唛头 / 印刷附件" min-width="136">
      <template #default="{ row }">
        <div v-for="task in asRow(row).tasks" :key="task.id" class="break-words">
          <span v-if="row.tasks.length > 1" class="mr-8px text-secondary">{{ task.number }}</span>
          <PackagingPrintFiles
            :editable="canEditRow(asRow(row))"
            :selected="selectedPrintFiles(task.members)"
            @change="files => emit('printFiles', task.members, files)"
          />
        </div>
      </template>
    </ElTableColumn>
    <ElTableColumn label="需求操作" width="84">
      <template #default="{ row }">
        <RowActions
          menu-only
          :label="`${row.task_number} ${row.material_name} 选择操作`"
          :actions="requirementActions(asRow(row))"
          @select="key => selectRequirement(asRow(row), key)"
        />
      </template>
    </ElTableColumn>
    <template #empty>{{ emptyText }}</template>
  </ElTable>
</template>

<style scoped lang="scss">
.packaging-lines {
  :deep(.el-table__body td.el-table__cell) {
    padding: 6px 0;
  }

  :deep(.el-date-editor.el-input) {
    width: 100%;
  }
}
</style>
