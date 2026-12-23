<script setup lang="ts">
import type { Component } from 'vue';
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

/** 当前分区的用料表。各分区只写自己的列，序号、采购、操作列共用 */
const columnsByTitle: Record<string, Component> = {
  管材类: ProfileColumns,
  五金件: HardwareColumns,
  塑料件类: PlasticColumns,
  辅料类: AuxiliaryColumns,
  面料类: FabricColumns,
  包材类: PackagingColumns,
  裁剪明细: CuttingColumns
};

const { activeSection, selectedLineIndex, canEdit, editorReferenceOptionsLoading, openLineDrawer, removeLine } =
  injectBomEditor();

const rowClassName = ({ rowIndex }: { rowIndex: number }) =>
  rowIndex === selectedLineIndex.value ? 'current-row' : '';

function selectLine(line: BomLineInput) {
  selectedLineIndex.value = activeSection.value?.lines.indexOf(line) ?? -1;
}
</script>

<template>
  <ElTable
    v-if="activeSection"
    :key="activeSection.title"
    v-loading="editorReferenceOptionsLoading && ['辅料类', '面料类'].includes(activeSection.title)"
    class="material-table"
    :data="activeSection.lines"
    :row-class-name="rowClassName"
    height="100%"
    scrollbar-always-on
    @row-click="selectLine"
  >
    <ElTableColumn type="index" label="序号" width="56" align="center" fixed="left" />
    <component :is="columnsByTitle[activeSection.title]" />
    <PurchaseColumn v-if="activeSection.title !== '裁剪明细'" />
    <ElTableColumn v-if="canEdit" label="操作" width="104" align="center" fixed="right">
      <template #default="{ $index }">
        <ElButton link type="primary" aria-label="编辑当前行" @click.stop="openLineDrawer($index)">编辑</ElButton>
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
  // 宽屏时列会变宽，输入框不跟着拉长
  :deep(.el-select) {
    width: 100%;
    max-width: 200px;
  }

  :deep(.component-source .el-select) {
    max-width: 260px;
  }

  :deep(.el-input) {
    max-width: 200px;
  }

  :deep(.cell) {
    padding: 0 8px;
  }
}
</style>
