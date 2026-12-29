<script setup lang="ts">
import { computed } from 'vue';
import { textSpans } from '@/utils/mergedCells';
import CutPiecePicker from '@/components/common/CutPiecePicker.vue';
import { useTubeOrderFormContext } from '../form-context';
import { mergedText } from '../plan-text';
import type { LineGroup } from '../plan-types';
import PlanCell from './plan-cell.vue';
import PlanGrid from './plan-grid.vue';

/** 逐行填写的计划明细；丝印先在表上选裁片 */
const {
  entry,
  columns,
  combined,
  mixedBomFormats,
  rows,
  visibleGroups,
  singlePrintPiece,
  emptyMessage,
  formLocked,
  singleSourceLoading,
  productRequests,
  retryProduct,
  products,
  productSelect,
  selectedProductIds,
  printPieceChoices,
  printChoiceParts,
  piecePickerVisible,
  togglePiece,
  closePieceDialog,
  applyPrintPieces
} = useTubeOrderFormContext();

/** 一款里上下一样的内容合成一格 */
const spans = computed(
  () =>
    new Map(
      visibleGroups.value.map(group => {
        const merged = columns.value.map(column => {
          const text = mergedText(column, group, { cutting: entry.cutting, mixed: mixedBomFormats.value });
          return text && ([column.key, text] as const);
        });
        return [group.id, textSpans(group.lines, merged)];
      })
    )
);
const nothingToShow = computed(() =>
  entry.printEntry && rows.value.length && printPieceChoices.value.length ? '请选择需要丝印的裁片' : emptyMessage.value
);
function groupEmptyText(group: LineGroup) {
  if (!group.context) return '正在加载 BOM…';
  return group.context.blockers.join('；') || '暂无可外发部位';
}
</script>

<template>
  <div id="tube-items" class="plan-frame">
    <!-- 多款连续勾选时，裁片面板不能抢走产品下拉的焦点。 -->
    <CutPiecePicker
      v-if="piecePickerVisible"
      title="选择丝印裁片"
      :summary="`已选 ${selectedProductIds.length} 份 BOM`"
      :groups="printChoiceParts"
      :product-count="selectedProductIds.length"
      :auto-focus="products.length <= 1 || !productSelect?.expanded"
      @toggle="togglePiece"
      @cancel="closePieceDialog"
      @confirm="applyPrintPieces"
    />
    <PlanGrid :columns="columns" label="委外计划明细" :inert="piecePickerVisible">
      <tbody
        v-for="group in visibleGroups"
        :key="group.id"
        class="product-lines"
        :class="{ 'is-single': singlePrintPiece }"
      >
        <tr v-if="group.loadError">
          <td v-if="combined" colspan="2">{{ group.label }}</td>
          <td :colspan="combined ? columns.length - 2 : columns.length">
            <span role="alert">{{ group.loadError.message }}</span>
            <ElButton
              v-if="group.loadError.retryable"
              class="ml-8px"
              link
              type="primary"
              :disabled="formLocked || singleSourceLoading || productRequests.has(group.id)"
              @click="retryProduct(group.id)"
            >
              重新加载
            </ElButton>
          </td>
        </tr>
        <tr v-for="(line, index) in group.lines" :key="line.row.component_identity">
          <PlanCell
            v-for="column in columns"
            :key="column.key"
            :line="line"
            :group="group"
            :column="column"
            :span="spans.get(group.id)?.[index]?.[column.key]"
            :class="{ 'is-rest': column !== columns[0] }"
          />
        </tr>
        <template v-if="!group.loadError && !group.rows.length">
          <tr v-if="combined">
            <td colspan="2">{{ group.label }}</td>
            <td :colspan="columns.length - 2" class="text-secondary">{{ groupEmptyText(group) }}</td>
          </tr>
          <tr v-else>
            <td :colspan="columns.length" class="empty-cell">{{ nothingToShow }}</td>
          </tr>
        </template>
      </tbody>
    </PlanGrid>
  </div>
</template>

<style scoped lang="scss">
// 选裁片的面板只盖住表格，不挡住上面的任务和产品
.plan-frame {
  position: relative;
  display: grid;
  min-width: 0;
  min-height: 200px;
  flex: 1 1 200px;
  grid-template: minmax(0, 1fr) / minmax(0, 1fr);
  border-top: 1px solid var(--erp-color-border);
  isolation: isolate;

  :deep(.print-piece-picker .muted) {
    color: var(--erp-color-text-secondary);
  }
}
</style>
