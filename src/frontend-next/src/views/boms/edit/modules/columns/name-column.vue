<script setup lang="ts">
import { computed } from 'vue';
import type { BomLineInput } from '@/types/bom';
import BomMaterialName from '../../../BomMaterialName.vue';
import { injectBomEditor } from '../../use-bom-editor';
import CellError from './cell-error.vue';
import LineColumn from './line-column.vue';
import NamePicker from './name-picker.vue';

/** 品名列：能编辑时直接在格子里选；待核选档和 AI 新建标记跟在名称后面 */
withDefaults(defineProps<{ label?: string }>(), { label: '品名' });
/** legacy：没有关联档案的旧明细可以换成别的输入方式 */
defineSlots<{ legacy?: (props: { row: BomLineInput }) => unknown }>();

const { activeSection, canEdit, aiCreatedByLine, pendingCatalogIds, canReviewCatalog, lineErrors, retiredNote } =
  injectBomEditor();
/** 旧品名已停用的行下面另有说明，不再重复标“待核” */
const isPending = (line: BomLineInput) =>
  canReviewCatalog.value && !line.material_catalog_archived && Boolean(line.id && pendingCatalogIds.value.has(line.id));
const aiCreated = (line: BomLineInput) => aiCreatedByLine.value.get(line.id || '');
/** 没有关联档案的旧明细要到编辑窗口或“待核选档”里处理 */
const canPick = (line: BomLineInput) =>
  canEdit.value && Boolean(!line.id || line.never_finished || line.material_catalog_id);
/** 有标记时加宽，平时保持窄，整张表才整齐 */
const width = computed(() =>
  activeSection.value?.lines.some(line => isPending(line) || aiCreated(line)?.length) ? 216 : 150
);
</script>

<template>
  <LineColumn :label="label" :width="width" fixed="left">
    <template #default="{ row }">
      <div v-if="canPick(row)" class="flex-y-center gap-6px">
        <NamePicker class="min-w-0 flex-1" :class="{ 'is-invalid': lineErrors(row).part_name }" :line="row" />
        <BomMaterialName :pending="isPending(row)" :ai-created="aiCreated(row)" />
      </div>
      <div v-else-if="canEdit && $slots.legacy" class="flex-y-center gap-6px">
        <slot name="legacy" :row="row" />
        <BomMaterialName :pending="isPending(row)" :ai-created="aiCreated(row)" />
      </div>
      <span v-else class="block truncate font-500">
        <BomMaterialName :name="row.part_name || '—'" :pending="isPending(row)" :ai-created="aiCreated(row)" />
      </span>
      <CellError :text="lineErrors(row).part_name || retiredNote(row)" :warning="!lineErrors(row).part_name" />
    </template>
  </LineColumn>
</template>
