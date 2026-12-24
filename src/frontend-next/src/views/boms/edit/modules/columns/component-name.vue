<script setup lang="ts">
import { computed } from 'vue';
import { Plus } from '@element-plus/icons-vue';
import { componentParent, isPartChild } from '@/utils/bomComposition';
import type { BomLineInput } from '@/types/bom';
import BomCuttingCatalogSelect from '../../../BomCuttingCatalogSelect.vue';
import BomMaterialName from '../../../BomMaterialName.vue';
import { injectBomEditor } from '../../use-bom-editor';
import CellError from './cell-error.vue';

/** 裁剪明细的品名：部位在前，它的裁片缩进挂在下面，用连线表示归属；裁片从部位上添加 */
const props = defineProps<{ line: BomLineInput; index: number }>();
const editor = injectBomEditor();
const { activeSection, selectedLineIndex, canEdit, catalogRefreshKey, lineErrors, cuttingQuantities } = editor;
const { aiCreatedByLine, pendingCatalogIds, canReviewCatalog, canAddCatalogName, canEditCatalogAttributes } = editor;

const lines = computed(() => activeSection.value?.lines ?? []);
const isPart = computed(() => props.line.component_kind === 'SEWN_PART');
const parent = computed(() => (isPart.value ? undefined : componentParent(props.line, lines.value)));
const nextLine = computed(() => lines.value[props.index + 1]);
/** 下面还有同一部位的裁片时，竖线要接着往下画 */
const continues = computed(() => {
  const part = isPart.value ? props.line : parent.value;
  return Boolean(part && nextLine.value && isPartChild(nextLine.value, part));
});
/** 旧品名已停用的行下面另有说明，不再重复标“待核” */
const isPending = computed(
  () =>
    canReviewCatalog.value && !props.line.material_catalog_archived && pendingCatalogIds.value.has(props.line.id || '')
);
const aiCreated = computed(() => aiCreatedByLine.value.get(props.line.id || ''));
const error = computed(() => {
  const errors = lineErrors(props.line);
  return errors.part_name || errors.component_children || errors.dialog;
});
/** 旧裁片的用量问题在品名上提示 */
const legacyError = computed(() => {
  const quantities = cuttingQuantities(props.line);
  return quantities.mode === 'legacy' ? '' : quantities.error || '';
});
</script>

<template>
  <span
    v-if="parent || (isPart && continues)"
    class="branch"
    :class="{ 'is-stem': isPart, 'is-last': parent && !continues }"
    aria-hidden="true"
  />
  <div
    class="flex-y-center gap-6px"
    :class="{ 'pl-28px': parent }"
    :title="parent && `属于部位“${parent.part_name || '未选品名'}”`"
  >
    <BomCuttingCatalogSelect
      v-if="line.component_kind"
      class="min-w-0 flex-1"
      :class="{ 'is-invalid': lineErrors(line).part_name }"
      :line="line"
      :refresh-key="catalogRefreshKey"
      :disabled="!canEdit"
      :can-add-catalog-name="canAddCatalogName"
      :can-edit-catalog-attributes="canEditCatalogAttributes"
      lazy
      @focusin="selectedLineIndex = index"
      @catalog-attribute-added="editor.updateCatalogDraftVersions"
    />
    <ElTooltip v-else-if="legacyError" placement="top-start" effect="light" :show-after="100">
      <template #content>
        <span role="alert">{{ legacyError }}</span>
      </template>
      <span class="legacy-name has-error" tabindex="0">{{ line.part_name || '—' }}</span>
    </ElTooltip>
    <span v-else class="legacy-name">{{ line.part_name || '—' }}</span>
    <span v-if="!line.component_kind && canEdit" class="shrink-0 text-12px text-secondary">点“编辑”选类型</span>
    <BomMaterialName :pending="isPending" :ai-created="aiCreated" />
    <ElButton v-if="isPart && canEdit" class="add-piece" size="small" :icon="Plus" @click.stop="editor.addPiece(line)">
      加裁片
    </ElButton>
  </div>
  <CellError :class="{ 'pl-28px': parent }" :text="error || editor.retiredNote(line)" :warning="!error" />
</template>

<style scoped lang="scss">
// 连线相对整个格子定位：部位下面起一段竖线，每个裁片接一段横线
.branch {
  position: absolute;
  top: 0;
  bottom: -1px;
  left: 18px;
  width: 14px;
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

  &.is-stem {
    top: calc(50% + 16px);

    &::after {
      display: none;
    }
  }
}

.add-piece {
  flex: none;
  padding: 0 8px;
}
</style>
