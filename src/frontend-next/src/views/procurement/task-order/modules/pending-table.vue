<script setup lang="ts">
import { computed, markRaw, ref } from 'vue';
import PurchaseQuantitySources from '../../PurchaseQuantitySources.vue';
import MaterialTooltip from '../../modules/material-tooltip.vue';
import { purchaseMaterialName } from '../../purchaseMaterialDisplay';
import AmountCell from '../../order-form/modules/cells/amount-cell.vue';
import DeliveryCell from '../../order-form/modules/cells/delivery-cell.vue';
import PriceCell from '../../order-form/modules/cells/price-cell.vue';
import QuantityCell from '../../order-form/modules/cells/quantity-cell.vue';
import SpecificationCell from '../../order-form/modules/cells/specification-cell.vue';
import SupplierCell from '../../order-form/modules/cells/supplier-cell.vue';
import {
  isOtherSpecificationPrice,
  isSectionRow,
  lastPurchaseFields,
  orderedNote,
  remainingText,
  sectionRows
} from '../task-lines';
import type { MaterialRow, PendingRow, SectionRow, TaskLineDraft } from '../task-lines';
import { useTaskOrderContext } from '../task-order-context';
import SectionFill from './section-fill.vue';
import SetPriceCell from './set-price-cell.vue';

/** 还没下单的物料，按分区归类，每个物料只占一行。每个可编辑格是独立组件，输入时只更新自己这一格 */
const props = defineProps<{
  cellClass: (scope: { row: TaskLineDraft; column: { label?: string } }) => string;
}>();
const emit = defineEmits<{ skip: [line: TaskLineDraft]; flag: [line: TaskLineDraft] }>();
const { taskLines, canEdit, busy, loading, purchasePriceUnit, removeExtra } = useTaskOrderContext();

// 表格只需观察行的增减和顺序，格内仍绑定原来的响应式明细。
const rows = computed(() => markRaw(sectionRows(taskLines.value.slice())));
const isSection = (row: unknown) => isSectionRow(row as PendingRow);
const asSection = (row: unknown) => row as SectionRow;
const asMaterial = (row: unknown) => row as MaterialRow;
const lineOf = (row: unknown) => asMaterial(row).line;

const rowClassName = ({ row }: { row: unknown }) => (isSection(row) ? 'is-section' : '');
const cellClassName = ({ row, column }: { row: unknown; column: { label?: string } }) =>
  isSection(row) ? '' : props.cellClass({ row: lineOf(row), column });

/** 一套一个价：单价、交期、金额各合成一格，左边用右括号括住这一套的料 */
const setColumns = ['采购单价', '采购交期', '采购金额（元）'];
/** 分类标题行：供应商、交期前面的空格子合起来写说明 */
const sectionSpans: Record<string, number> = { 规格: 3, 颜色: 0, 建议采购量: 0, 实际采购数量: 2, 采购单价: 0 };
function spanMethod({ row, column }: { row: unknown; column: { label?: string } }): [number, number] {
  if (isSection(row)) {
    const width = sectionSpans[column.label ?? ''] ?? 1;
    return width ? [1, width] : [0, 0];
  }
  const { set } = asMaterial(row);
  if (!set || !setColumns.includes(column.label ?? '')) return [1, 1];
  return set.start === asMaterial(row).index ? [set.size, 1] : [0, 0];
}
/** 整套的金额记在发起按套计价的那一行上 */
const amountLine = (row: unknown) => asMaterial(row).set?.anchor ?? lineOf(row);

/** 整张表共用一个气泡：鼠标移到或正在填供应商、单价时，显示上次的采购 */
const tip = ref<InstanceType<typeof MaterialTooltip>>();
function showLast(row: unknown, event: Event) {
  const fields = lastPurchaseFields(lineOf(row), purchasePriceUnit(lineOf(row)));
  if (fields.length) tip.value?.show(fields, event.currentTarget as HTMLElement);
}
const hideLast = () => tip.value?.hide();
/** 正在填这一格时，鼠标移开也不收 */
function leaveLast(event: Event) {
  if (!(event.currentTarget as HTMLElement).contains(document.activeElement)) hideLast();
}
</script>

<template>
  <div @scroll.capture="hideLast">
    <ElTable
      v-loading="loading"
      :data="rows"
      row-key="key"
      class="pending-table"
      :row-class-name="rowClassName"
      :cell-class-name="cellClassName"
      :span-method="spanMethod"
      data-testid="pending-lines"
    >
      <ElTableColumn label="分类 / 物料" min-width="184" fixed>
        <template #default="{ row }">
          <span v-if="isSection(row)" class="whitespace-nowrap">
            <strong class="font-600">{{ asSection(row).title }}</strong>
            <span class="ml-8px text-secondary">{{ asSection(row).lines.length }}</span>
          </span>
          <template v-else>
            <span class="branch" :class="{ 'is-last': asMaterial(row).isLast }" aria-hidden="true" />
            <span class="block truncate pl-20px font-500" :title="purchaseMaterialName(lineOf(row))">
              {{ purchaseMaterialName(lineOf(row)) }}
              <span v-if="asMaterial(row).movedFrom" class="ml-4px text-12px text-secondary font-400">
                {{ asMaterial(row).movedFrom }}
              </span>
            </span>
          </template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="规格" min-width="100">
        <template #default="{ row }">
          <SpecificationCell v-if="!isSection(row)" :line="lineOf(row)" />
          <div v-else-if="canEdit" class="text-right text-secondary">统一设置{{ asSection(row).title }}供应商</div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="颜色" min-width="78" show-overflow-tooltip>
        <template #default="{ row }">
          <template v-if="!isSection(row)">{{ lineOf(row).material_color || '—' }}</template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="建议采购量" min-width="104" align="right" class-name="whitespace-nowrap">
        <template #default="{ row }">
          <template v-if="!isSection(row)">
            <PurchaseQuantitySources
              v-if="lineOf(row).task_line.source_snapshot.source_contributions?.length"
              :contributions="lineOf(row).task_line.source_snapshot.source_contributions!"
              :note="orderedNote(lineOf(row).task_line)"
            >
              {{ remainingText(lineOf(row).task_line) }}
            </PurchaseQuantitySources>
            <template v-else>{{ remainingText(lineOf(row).task_line) }}</template>
          </template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="供应商" min-width="126" class-name="is-editable">
        <template #default="{ row }">
          <SupplierCell v-if="!isSection(row)" :line="lineOf(row)" :index="asMaterial(row).index" />
          <SectionFill v-else-if="canEdit" :section="asSection(row)" field="supplier_id" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="实际采购数量" width="120" class-name="is-editable">
        <template #default="{ row }">
          <QuantityCell v-if="!isSection(row)" :line="lineOf(row)" :index="asMaterial(row).index" />
          <div v-else-if="canEdit" class="text-right text-secondary">统一设置{{ asSection(row).title }}交期</div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="采购单价" width="142" class-name="is-editable">
        <template #default="{ row }">
          <SetPriceCell v-if="!isSection(row) && asMaterial(row).set" :set="asMaterial(row).set!" />
          <div
            v-else-if="!isSection(row)"
            :class="{ 'is-other-specification': isOtherSpecificationPrice(lineOf(row)) }"
            data-testid="price-with-last"
            @mouseenter="showLast(row, $event)"
            @mouseleave="leaveLast"
            @focusin="showLast(row, $event)"
            @focusout="hideLast"
          >
            <PriceCell :line="lineOf(row)" :index="asMaterial(row).index" />
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="采购交期" width="126" class-name="is-editable">
        <template #default="{ row }">
          <DeliveryCell v-if="!isSection(row)" :line="lineOf(row)" :index="asMaterial(row).index" />
          <SectionFill v-else-if="canEdit" :section="asSection(row)" field="delivery_date" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="采购金额（元）" width="112" align="right">
        <template #default="{ row }"><AmountCell v-if="!isSection(row)" :line="amountLine(row)" /></template>
      </ElTableColumn>
      <ElTableColumn v-if="canEdit" label="操作" width="94" align="center" fixed="right">
        <template #default="{ row }">
          <template v-if="!isSection(row)">
            <ElButton v-if="lineOf(row).extra" link type="primary" :disabled="busy" @click="removeExtra(lineOf(row))">
              取消
            </ElButton>
            <div v-else class="flex justify-center gap-6px whitespace-nowrap">
              <ElButton link type="primary" :disabled="busy" @click="emit('skip', lineOf(row))">不买</ElButton>
              <ElButton class="ml-0!" link type="primary" :disabled="busy" @click="emit('flag', lineOf(row))">
                有问题
              </ElButton>
            </div>
          </template>
        </template>
      </ElTableColumn>
      <template #empty>
        <span v-if="!loading" class="block py-28px">没有要下单的物料了。</span>
        <span v-else></span>
      </template>
    </ElTable>
    <MaterialTooltip ref="tip" />
  </div>
</template>

<style scoped lang="scss">
.pending-table {
  :deep(.cell) {
    padding: 0 8px;
  }

  :deep(.el-table__body td.el-table__cell) {
    height: 44px;
    padding: 5px 0;
  }

  // 分区标题和 BOM 裁剪明细里的部位同一种样子：浅底色，上边一条线
  :deep(.is-section > td.el-table__cell) {
    background: var(--erp-color-subtle);
    box-shadow: inset 0 1px 0 var(--erp-color-control-border);
  }

  :deep(.is-editable .cell) {
    padding: 0 6px;
  }

  // 智能体填的格子，改过就没有底色
  :deep(td.is-assistant-filled.el-table__cell) {
    --el-table-row-hover-bg-color: var(--erp-color-warning-soft);

    background: var(--erp-color-warning-soft);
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

// 从别的规格带出来的单价，改过以前用提醒色
.is-other-specification :deep(.el-input__inner) {
  color: var(--erp-color-warning);
}

// 归属连线相对整个格子定位，和裁剪明细的画法一致
.branch {
  position: absolute;
  top: 0;
  bottom: -1px;
  left: 14px;
  width: 10px;
  border-left: 1px solid var(--erp-color-border-strong);
  pointer-events: none;

  &::after {
    position: absolute;
    top: 50%;
    right: 0;
    left: 0;
    border-top: 1px solid var(--erp-color-border-strong);
    content: '';
  }

  &.is-last {
    bottom: 50%;

    &::after {
      top: 100%;
    }
  }
}
</style>
