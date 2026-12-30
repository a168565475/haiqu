<script setup lang="ts">
import { computed, markRaw, ref } from 'vue';
import { mergeRows, needsBrace } from '@/utils/mergedCells';
import type { CellSizes } from '@/utils/mergedCells';
import RightBrace from '@/components/common/RightBrace.vue';
import PurchaseQuantitySources from '../../PurchaseQuantitySources.vue';
import { purchaseMaterialName } from '../../purchaseMaterialDisplay';
import MaterialTooltip from '../../modules/material-tooltip.vue';
import AmountCell from '../../order-form/modules/cells/amount-cell.vue';
import PriceCell from '../../order-form/modules/cells/price-cell.vue';
import QuantityCell from '../../order-form/modules/cells/quantity-cell.vue';
import SpecificationCell from '../../order-form/modules/cells/specification-cell.vue';
import { fansOut, materialText, sharesText } from '../line-order';
import type { MaterialField } from '../line-order';
import {
  categoryLines,
  categoryName,
  isSectionRow,
  lastPurchaseFields,
  orderedNote,
  remainingText,
  sectionRows
} from '../task-lines';
import type { MarkTarget, MaterialRow, PendingRow, SectionRow, TaskLineDraft } from '../task-lines';
import { useTaskOrderContext } from '../task-order-context';
import MergedText from './merged-text.vue';
import SectionFill from './section-fill.vue';
import SetPriceCell from './set-price-cell.vue';
import SharedTerm from './shared-term.vue';

/** 还没下单的物料，按分区归类，每个物料只占一行。每个可编辑格是独立组件，输入时只更新自己这一格 */
const props = defineProps<{
  cellClass: (scope: { row: TaskLineDraft; column: { label?: string } }) => string;
}>();
const emit = defineEmits<{ skip: [mark: MarkTarget]; flag: [mark: MarkTarget] }>();
const { taskLines, canEdit, busy, loading, purchasePriceUnit, removeExtra, termSizes, setSizes } =
  useTaskOrderContext();

// 表格只需观察行的增减和顺序，格内仍绑定原来的响应式明细。
const rows = computed(() => markRaw(sectionRows(taskLines.value.slice())));
const isSection = (row: unknown) => isSectionRow(row as PendingRow);
const asSection = (row: unknown) => row as SectionRow;
const asMaterial = (row: unknown) => row as MaterialRow;
const lineOf = (row: unknown) => asMaterial(row).line;

const oneLine = (row: unknown): MarkTarget => ({
  name: purchaseMaterialName(lineOf(row)),
  lines: [lineOf(row).task_line]
});
/** 整个分类一起标 */
const wholeSection = (row: unknown): MarkTarget => ({
  name: categoryName(asSection(row).title),
  whole: true,
  lines: categoryLines(taskLines.value, asSection(row).title).map(line => line.task_line)
});

const rowClassName = ({ row }: { row: unknown }) => (isSection(row) ? 'is-section' : '');
const cellClassName = ({ row, column }: { row: unknown; column: { label?: string } }) =>
  isSection(row) ? '' : props.cellClass({ row: lineOf(row), column });

const materials = computed(() => rows.value.filter((row): row is MaterialRow => !isSectionRow(row)));
const texts = computed(() => materials.value.map(({ line }) => materialText(line)));
/** 品名、材质、规格、颜色：同一分类里上下相邻、写的一样，就合成一格。哪几列能合并看分类 */
const textSizes = computed(() => {
  // 智能体选中的料按行标底色，标了和没标的不能合在一起
  const shades = materials.value.map(({ line }) => props.cellClass({ row: line, column: { label: '分类 / 物料' } }));
  const sizesOf = (field: MaterialField) =>
    mergeRows(materials.value.length, (previous, current) => {
      const [above, below] = [materials.value[previous], materials.value[current]];
      if (above.isLast || (field === 'name' && shades[previous] !== shades[current])) return false;
      return sharesText(above.line, below.line, field);
    });
  return {
    name: sizesOf('name'),
    material: sizesOf('material'),
    specification: sizesOf('specification'),
    color: sizesOf('color')
  };
});

const columnSizes = computed<Record<string, CellSizes>>(() => ({
  '分类 / 物料': textSizes.value.name,
  材质: textSizes.value.material,
  规格: textSizes.value.specification,
  颜色: textSizes.value.color,
  供应商: termSizes.supplier_id.value,
  采购单价: setSizes.value,
  采购交期: termSizes.delivery_date.value,
  '金额（元）': setSizes.value
}));
/** 左边还分着，用右括号把左边几行括到这一格；面料反过来，由这一格分到右边几行 */
const columnOrder: MaterialField[] = ['name', 'material', 'specification', 'color'];
function textCell(row: unknown, field: MaterialField) {
  const { index, line } = asMaterial(row);
  const sizes = textSizes.value;
  const besides = (step: number) => {
    const neighbor = columnOrder[columnOrder.indexOf(field) + step];
    return Boolean(neighbor) && needsBrace(sizes[field], sizes[neighbor], index);
  };
  return {
    text: texts.value[index][field],
    merged: sizes[field][index] > 1,
    brace: besides(-1),
    fan: fansOut(line) && besides(1)
  };
}
/** 合并的品名一直连到这一组的最后一行，那一行是分区末尾时连线收口 */
const endsSection = (row: unknown) => {
  const { index } = asMaterial(row);
  return materials.value[index + Math.max(textSizes.value.name[index], 1) - 1].isLast;
};

/** 分类标题行：供应商、交期前面的空格子合起来写说明 */
const sectionSpans: Record<string, number> = { 材质: 4, 规格: 0, 颜色: 0, 建议采购量: 0, 实际采购数量: 2, 采购单价: 0 };
function spanMethod({ row, column }: { row: unknown; column: { label?: string } }): [number, number] {
  const label = column.label ?? '';
  if (isSection(row)) {
    const width = sectionSpans[label] ?? 1;
    return width ? [1, width] : [0, 0];
  }
  const size = columnSizes.value[label]?.[asMaterial(row).index] ?? 1;
  return size ? [size, 1] : [0, 0];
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
      <ElTableColumn label="分类 / 物料" min-width="146" class-name="is-first" fixed>
        <template #default="{ row }">
          <span v-if="isSection(row)" class="whitespace-nowrap">
            <strong class="font-600">{{ asSection(row).title }}</strong>
            <span class="ml-8px text-secondary">{{ asSection(row).lines.length }}</span>
          </span>
          <template v-else>
            <span class="branch" :class="{ 'is-last': endsSection(row) }" aria-hidden="true" />
            <span class="material-name font-500" :title="texts[asMaterial(row).index].name">
              {{ texts[asMaterial(row).index].name }}
              <span v-if="asMaterial(row).movedFrom" class="ml-4px text-12px text-secondary font-400">
                {{ asMaterial(row).movedFrom }}
              </span>
            </span>
            <RightBrace v-if="textCell(row, 'name').fan" reverse />
          </template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="材质" min-width="84">
        <template #default="{ row }">
          <MergedText v-if="!isSection(row)" v-bind="textCell(row, 'material')" />
          <div v-else-if="canEdit" class="flex-y-center gap-10px whitespace-nowrap">
            <template v-if="wholeSection(row).lines.length">
              <ElButton link type="primary" :disabled="busy" @click="emit('skip', wholeSection(row))">
                {{ categoryName(asSection(row).title) }}都不买
              </ElButton>
              <ElButton class="ml-0!" link type="primary" :disabled="busy" @click="emit('flag', wholeSection(row))">
                {{ categoryName(asSection(row).title) }}都有问题
              </ElButton>
            </template>
            <span class="ml-auto text-secondary">统一设置{{ asSection(row).title }}供应商</span>
          </div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="规格" min-width="90">
        <template #default="{ row }">
          <template v-if="!isSection(row)">
            <MergedText v-if="textCell(row, 'specification').merged" v-bind="textCell(row, 'specification')" />
            <SpecificationCell v-else :line="lineOf(row)" />
          </template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="颜色" min-width="82">
        <template #default="{ row }">
          <MergedText v-if="!isSection(row)" v-bind="textCell(row, 'color')" />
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
      <ElTableColumn label="供应商" min-width="120" class-name="is-editable">
        <template #default="{ row }">
          <SharedTerm v-if="!isSection(row)" :line="lineOf(row)" :index="asMaterial(row).index" field="supplier_id" />
          <SectionFill v-else-if="canEdit" :section="asSection(row)" field="supplier_id" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="实际采购数量" width="124" class-name="is-editable">
        <template #default="{ row }">
          <QuantityCell v-if="!isSection(row)" :line="lineOf(row)" :index="asMaterial(row).index" />
          <div v-else-if="canEdit" class="text-right text-secondary">统一设置{{ asSection(row).title }}交期</div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="采购单价" width="128" class-name="is-editable">
        <template #default="{ row }">
          <SetPriceCell v-if="!isSection(row) && asMaterial(row).set" :set="asMaterial(row).set!" />
          <div
            v-else-if="!isSection(row)"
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
      <ElTableColumn label="采购交期" width="128" class-name="is-editable">
        <template #default="{ row }">
          <SharedTerm v-if="!isSection(row)" :line="lineOf(row)" :index="asMaterial(row).index" field="delivery_date" />
          <SectionFill v-else-if="canEdit" :section="asSection(row)" field="delivery_date" />
        </template>
      </ElTableColumn>
      <ElTableColumn label="金额（元）" width="88" align="right">
        <template #default="{ row }"><AmountCell v-if="!isSection(row)" :line="amountLine(row)" /></template>
      </ElTableColumn>
      <ElTableColumn v-if="canEdit" label="操作" width="92" align="center" fixed="right">
        <template #default="{ row }">
          <template v-if="!isSection(row)">
            <ElButton v-if="lineOf(row).extra" link type="primary" :disabled="busy" @click="removeExtra(lineOf(row))">
              取消
            </ElButton>
            <div v-else class="flex justify-center gap-6px whitespace-nowrap">
              <ElButton link type="primary" :disabled="busy" @click="emit('skip', oneLine(row))">不买</ElButton>
              <ElButton class="ml-0!" link type="primary" :disabled="busy" @click="emit('flag', oneLine(row))">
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

  :deep(.is-first .cell) {
    padding-left: 16px;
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

// 名字长时折成两行，行高不变
.material-name {
  display: -webkit-box;
  overflow: hidden;
  padding-left: 20px;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-height: 17px;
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
