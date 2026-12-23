<script setup lang="ts">
import { computed } from 'vue';
import { useRoute } from 'vue-router';
import { useAuthStore } from '@/stores/auth';
import type { WarehouseDrill, WarehouseQueue } from '@/types/warehouseWorkbench';
import DocumentPage from './modules/document-page.vue';
import WarehouseCard from './modules/warehouse-card.vue';

/** 仓库待办：不带 queue 是工作台小卡片，带 queue 是清单，再带 kind 和 id 直接看这张单 */
const props = defineProps<{ queue?: WarehouseQueue }>();
const route = useRoute();
const auth = useAuthStore();
const drill = computed<WarehouseDrill | null>(() => {
  if (!props.queue) return null;
  const { kind, id } = route.query;
  return typeof kind === 'string' && typeof id === 'string'
    ? { type: 'detail', queue: props.queue, kind, id }
    : { type: 'items', queue: props.queue };
});
</script>

<template>
  <DocumentPage v-if="drill" :key="auth.identityGeneration + route.fullPath" :initial="drill" />
  <WarehouseCard v-else />
</template>
