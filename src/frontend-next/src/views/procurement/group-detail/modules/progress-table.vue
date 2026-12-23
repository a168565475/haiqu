<script setup lang="ts">
import { ref } from 'vue';
import type { PurchaseGroup, PurchaseGroupProgressLine } from '@/types/purchaseGroup';
import PurchaseQuantitySources from '../../PurchaseQuantitySources.vue';
import MaterialTooltip from '../../modules/material-tooltip.vue';
import {
  purchaseMaterialColor,
  purchaseMaterialName,
  purchaseMaterialSpecification
} from '../../purchaseMaterialDisplay';
import { lineAttributeFields, progressText, quantityText, remainingText } from '../progress-line';

/** 每项材料从建议量、采购到入库的进度 */
defineProps<{ progress: PurchaseGroup['progress'] }>();

const tooltip = ref<InstanceType<typeof MaterialTooltip>>();
const asLine = (row: unknown) => row as PurchaseGroupProgressLine;

function baseName({ source_snapshot: source }: PurchaseGroupProgressLine) {
  return source.part_name_snapshot || source.material_snapshot || source.raw_material_snapshot;
}

/** 原料编号与品名不同时才另外列出 */
function rawMaterial({ source_snapshot: source }: PurchaseGroupProgressLine) {
  return source.raw_material_snapshot === source.part_name_snapshot ? '' : source.raw_material_snapshot;
}

function showAttributes(line: PurchaseGroupProgressLine, cell: HTMLElement) {
  tooltip.value?.show(lineAttributeFields(line), cell);
}

function hideAttributes() {
  tooltip.value?.hide();
}
</script>

<template>
  <div @scroll.capture="hideAttributes">
    <ElTable
      :data="progress.lines"
      row-key="id"
      data-testid="progress-table"
      :empty-text="progress.status === 'COMPLETED' ? '本单材料已全部改为外供' : '暂无材料明细，来源待核对'"
      @cell-mouse-enter="(row, _column, cell) => showAttributes(asLine(row), cell)"
      @cell-mouse-leave="hideAttributes"
    >
      <ElTableColumn prop="line_number" label="序号" width="56" fixed="left" />
      <ElTableColumn label="分类" width="88">
        <template #default="{ row }">{{ row.source_snapshot.category_snapshot || '—' }}</template>
      </ElTableColumn>
      <ElTableColumn label="物料信息" min-width="170">
        <template #default="{ row }">
          <div class="font-500">{{ purchaseMaterialName(row.source_snapshot, baseName(asLine(row))) }}</div>
          <div v-if="rawMaterial(asLine(row))" class="text-secondary">{{ rawMaterial(asLine(row)) }}</div>
        </template>
      </ElTableColumn>
      <ElTableColumn label="规格" min-width="140">
        <template #default="{ row }">
          <span
            tabindex="0"
            data-testid="progress-specification"
            :aria-label="`查看材料属性：${baseName(asLine(row)) || '未命名物料'}`"
            @focus="showAttributes(asLine(row), $event.currentTarget as HTMLElement)"
            @blur="hideAttributes"
            @keydown.esc="hideAttributes"
          >
            {{ purchaseMaterialSpecification(row.source_snapshot) }}
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="颜色" min-width="100">
        <template #default="{ row }">{{ purchaseMaterialColor(row.source_snapshot) }}</template>
      </ElTableColumn>
      <ElTableColumn label="BOM 建议量" min-width="104" align="right">
        <template #default="{ row }">
          <PurchaseQuantitySources
            v-if="row.source_snapshot.source_contributions?.length"
            :contributions="row.source_snapshot.source_contributions"
          >
            {{ quantityText(asLine(row), row.required_quantity) }}
          </PurchaseQuantitySources>
          <template v-else>{{ quantityText(asLine(row), row.required_quantity) }}</template>
        </template>
      </ElTableColumn>
      <ElTableColumn label="累计采购" min-width="104" align="right">
        <template #default="{ row }">{{ quantityText(asLine(row), row.purchased_quantity) }}</template>
      </ElTableColumn>
      <ElTableColumn label="正在采购" min-width="104" align="right">
        <template #default="{ row }">
          {{ quantityText(asLine(row), row.in_progress_quantity ?? '待核对', row.in_progress_bar_count) }}
        </template>
      </ElTableColumn>
      <ElTableColumn label="还差数量" min-width="104" align="right">
        <template #default="{ row }">
          <span class="font-500">{{ remainingText(asLine(row)) }}</span>
        </template>
      </ElTableColumn>
      <ElTableColumn label="合格入库" min-width="104" align="right">
        <template #default="{ row }">
          {{ quantityText(asLine(row), row.accepted_quantity, row.accepted_bar_count) }}
        </template>
      </ElTableColumn>
      <ElTableColumn label="入库进度" width="104" align="right">
        <template #default="{ row }">
          <strong
            class="font-600"
            :class="{ 'is-satisfied': row.is_satisfied, 'is-unknown': row.progress_percent === null }"
          >
            {{ progressText(asLine(row)) }}
          </strong>
        </template>
      </ElTableColumn>
    </ElTable>
    <MaterialTooltip ref="tooltip" />
  </div>
</template>

<style scoped lang="scss">
.is-satisfied {
  color: var(--erp-color-success);
}

.is-unknown {
  color: var(--erp-color-warning);
}
</style>
