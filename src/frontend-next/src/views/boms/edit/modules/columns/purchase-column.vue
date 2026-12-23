<script setup lang="ts">
import { injectBomEditor } from '../../use-bom-editor';
import LineColumn from './line-column.vue';

const { canEdit } = injectBomEditor();
</script>

<template>
  <LineColumn label="是否采购" :width="116">
    <template #default="{ row }">
      <ElSelect
        v-if="canEdit"
        :model-value="row.purchase_required ?? true"
        aria-label="是否采购"
        @update:model-value="row.purchase_required = $event"
      >
        <ElOption label="需要采购" :value="true" />
        <ElOption label="外供" :value="false" />
      </ElSelect>
      <template v-else>{{ row.purchase_required === false ? '外供' : '需要采购' }}</template>
    </template>
  </LineColumn>
</template>
