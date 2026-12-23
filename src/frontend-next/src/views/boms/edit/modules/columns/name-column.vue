<script setup lang="ts">
import { computed } from 'vue';
import type { BomLineInput } from '@/types/bom';
import BomMaterialName from '../../../BomMaterialName.vue';
import { injectBomEditor } from '../../use-bom-editor';
import LineColumn from './line-column.vue';

/** 品名列：待核选档和 AI 新建标记跟在名称后面 */
withDefaults(defineProps<{ label?: string; minWidth?: number }>(), { label: '品名', minWidth: 170 });

const { activeSection, aiCreatedByLine, pendingCatalogIds, canReviewCatalog } = injectBomEditor();
const hasAiOrigins = computed(() =>
  activeSection.value?.lines.some(line => line.id && aiCreatedByLine.value.has(line.id))
);
const isPending = (line: BomLineInput) =>
  canReviewCatalog.value && Boolean(line.id && pendingCatalogIds.value.has(line.id));
const aiCreated = (line: BomLineInput) => aiCreatedByLine.value.get(line.id || '');
</script>

<template>
  <LineColumn :label="label" :min-width="hasAiOrigins ? 228 : minWidth" fixed="left">
    <template #default="{ row }">
      <span class="block truncate font-500">
        <BomMaterialName :name="row.part_name || '—'" :pending="isPending(row)" :ai-created="aiCreated(row)" />
      </span>
    </template>
  </LineColumn>
</template>
