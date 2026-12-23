<script setup lang="ts">
import TitleCell from '@/components/list/title-cell.vue';
import type { ProductSummary, Requirement } from '../create-model';

/** 逐个产品填包装要求和生产要求 */
defineProps<{ rows: ProductSummary[] }>();
const emit = defineEmits<{ change: [key: string, requirement: Requirement, value: string] }>();
const requirements: Array<{ name: Requirement; label: string }> = [
  { name: 'packaging', label: '包装要求' },
  { name: 'production', label: '生产要求' }
];
</script>

<template>
  <ElTable :data="rows" row-key="key">
    <ElTableColumn label="产品" min-width="200">
      <template #default="{ row }">
        <TitleCell :title="row.name" :note="row.description" />
      </template>
    </ElTableColumn>
    <ElTableColumn v-for="{ name, label } in requirements" :key="name" :label="label" min-width="300">
      <template #default="{ row }">
        <ElInput
          class="py-6px"
          :model-value="row[name]"
          type="textarea"
          :autosize="{ minRows: 2, maxRows: 6 }"
          maxlength="2000"
          :aria-label="`${row.name}${label}`"
          @update:model-value="emit('change', row.key, name, $event)"
        />
      </template>
    </ElTableColumn>
  </ElTable>
</template>
