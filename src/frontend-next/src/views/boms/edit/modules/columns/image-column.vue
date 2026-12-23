<script setup lang="ts">
import BomLineImageSummary from '@/components/BomLineImageSummary.vue';
import { injectBomEditor } from '../../use-bom-editor';
import LineColumn from './line-column.vue';

const { canEdit, openLineImageManager } = injectBomEditor();
</script>

<template>
  <LineColumn label="图片" :width="200">
    <template #default="{ row, index }">
      <BomLineImageSummary :line="row" :editable="canEdit" @open="openLineImageManager(index)" />
    </template>
  </LineColumn>
</template>
