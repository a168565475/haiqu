<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue';
import type { Component } from 'vue';
import type { TableInstance } from 'element-plus';
import type { BomLineInput } from '@/types/bom';
import { injectBomEditor } from '../use-bom-editor';
import AuxiliaryColumns from './columns/auxiliary-columns.vue';
import CuttingColumns from './columns/cutting-columns.vue';
import FabricColumns from './columns/fabric-columns.vue';
import HardwareColumns from './columns/hardware-columns.vue';
import PackagingColumns from './columns/packaging-columns.vue';
import PlasticColumns from './columns/plastic-columns.vue';
import ProfileColumns from './columns/profile-columns.vue';
import PurchaseColumn from './columns/purchase-column.vue';
import TubeColumns from './columns/tube-columns.vue';

/** 当前分区的用料表，直接在格子里填。各分区只写自己的列，序号、采购、操作列共用；偶尔才填的放在编辑窗口 */
const columnsByTitle: Record<string, Component> = {
  五金件: HardwareColumns,
  塑料件类: PlasticColumns,
  辅料类: AuxiliaryColumns,
  面料类: FabricColumns,
  包材类: PackagingColumns,
  裁剪明细: CuttingColumns
};

const editor = injectBomEditor();
const { activeSection, selectedLineIndex, canEdit, editorReferenceOptionsLoading, removeLine, copyToNextLine } = editor;
const { choosingNameIndex, revealedLineIndex, isMissing, flagText } = editor;

const table = ref<TableInstance>();
const columns = computed(() => {
  if (activeSection.value?.title === '管材类') return canEdit.value ? TubeColumns : ProfileColumns;
  return columnsByTitle[activeSection.value?.title ?? ''];
});
const rowKey = (line: BomLineInput) => line.id || line.client_key || '';
const rowClassName = ({ row, rowIndex }: { row: BomLineInput; rowIndex: number }) =>
  [rowIndex === selectedLineIndex.value && 'current-row', row.component_kind === 'SEWN_PART' && 'is-part']
    .filter(Boolean)
    .join(' ');

function selectLine(line: BomLineInput) {
  selectedLineIndex.value = activeSection.value?.lines.indexOf(line) ?? -1;
}

/** 管材先等这一行算完，窗口里看到的才是最新的重量 */
async function openDialog(line: BomLineInput) {
  await editor.settleTube(line);
  const index = activeSection.value?.lines.indexOf(line) ?? -1;
  if (index >= 0) editor.openLineDrawer(index);
}

/** 新增一行后直接打开它的品名选择。要等这次点击完全结束，否则会被当成点了外面又关上 */
let openTimer: number | undefined;
function openNamePicker(index: number) {
  const rows = (table.value?.$el as HTMLElement | undefined)?.querySelectorAll('.el-table__row');
  const trigger = rows?.[index]?.querySelector<HTMLElement>('.material-name-trigger');
  trigger?.scrollIntoView?.({ block: 'nearest' });
  trigger?.click();
}
watch(choosingNameIndex, index => {
  if (index < 0) return;
  choosingNameIndex.value = -1;
  window.clearTimeout(openTimer);
  openTimer = window.setTimeout(() => openNamePicker(index), 50);
});
/** 从“还差 N 处”或问题清单跳过来，把那一行滚到中间；要等分区切换和红字提示撑开行高以后 */
let revealTimer: number | undefined;
function revealRow(index: number) {
  const rows = (table.value?.$el as HTMLElement | undefined)?.querySelectorAll('.el-table__row');
  rows?.[index]?.scrollIntoView?.({ block: 'center' });
}
watch(revealedLineIndex, index => {
  if (index < 0) return;
  revealedLineIndex.value = -1;
  window.clearTimeout(revealTimer);
  revealTimer = window.setTimeout(() => revealRow(index), 50);
});
onBeforeUnmount(() => {
  window.clearTimeout(openTimer);
  window.clearTimeout(revealTimer);
});
</script>

<template>
  <ElTable
    v-if="activeSection"
    ref="table"
    :key="activeSection.title"
    v-loading="editorReferenceOptionsLoading && ['辅料类', '面料类'].includes(activeSection.title)"
    class="material-table"
    :data="activeSection.lines"
    :row-key="rowKey"
    :row-class-name="rowClassName"
    height="100%"
    scrollbar-always-on
    @row-click="selectLine"
  >
    <ElTableColumn label="序号" width="46" align="center" fixed="left">
      <template #default="{ row, $index }">
        <span class="line-number">
          {{ $index + 1 }}
          <i v-if="flagText(row)" class="missing-dot" role="img" :title="flagText(row)" :aria-label="flagText(row)" />
          <i v-else-if="isMissing(row)" class="missing-dot" role="img" aria-label="还没填完" />
        </span>
      </template>
    </ElTableColumn>
    <component :is="columns" />
    <PurchaseColumn v-if="activeSection.title !== '裁剪明细'" />
    <ElTableColumn v-if="canEdit" label="操作" width="120" align="center" fixed="right" class-name="whitespace-nowrap">
      <template #default="{ row, $index }">
        <ElButton link type="primary" aria-label="编辑当前行" @click.stop="openDialog(row)">编辑</ElButton>
        <ElButton link type="primary" aria-label="复制到下一行" title="复制到下一行" @click.stop="copyToNextLine(row)">
          复制
        </ElButton>
        <ElButton link type="danger" aria-label="删除当前行" @click.stop="removeLine($index)">删除</ElButton>
      </template>
    </ElTableColumn>
    <template #empty>
      {{ canEdit ? '暂无用料，点击“添加材料”开始录入' : '暂无用料' }}
    </template>
  </ElTable>
</template>

<style scoped lang="scss">
.material-table {
  // 品名框的边框、圆角和旁边的输入框一致
  --erp-dialog-input-border: var(--el-input-border-color, var(--el-border-color));

  :deep(.cell) {
    padding: 0 6px;
  }

  :deep(.el-table__body td.el-table__cell) {
    padding: 6px 0;
  }

  :deep(.el-select) {
    width: 100%;
  }

  // 没填完的行，序号右上角一个红点
  :deep(.line-number) {
    position: relative;
    font-variant-numeric: tabular-nums;

    .missing-dot {
      position: absolute;
      top: 0;
      right: -8px;
      width: 6px;
      height: 6px;
      border-radius: 50%;
      background: var(--erp-color-danger);
    }
  }

  // 裁剪明细：部位是一组的开头，底色和上边线把每组分开
  :deep(.is-part > td.el-table__cell) {
    box-shadow: inset 0 1px 0 var(--erp-color-control-border);
  }

  :deep(.is-part:not(.current-row, .hover-row, :hover) > td.el-table__cell) {
    background: var(--erp-color-subtle);
  }

  // 列宽按最长的选项算，左右少留一点，文字才放得下
  :deep(.el-select__wrapper) {
    gap: 4px;
    padding-inline: 8px;
  }

  :deep(.material-name-trigger) {
    border-radius: var(--erp-radius-control);
  }

  :deep(td.is-right .el-input__inner) {
    text-align: right;
  }

  :deep(.is-invalid .el-input__wrapper),
  :deep(.is-invalid .el-select__wrapper),
  :deep(.is-invalid .material-name-trigger) {
    box-shadow: 0 0 0 1px var(--erp-color-danger) inset;
  }
}
</style>
