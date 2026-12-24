<script setup lang="ts">
import { computed } from 'vue';
import { canOpenPage } from '@/router/pageAccess';
import { useAuthStore } from '@/stores/auth';
import type { WarehouseQueue, WarehouseRow } from '@/types/warehouseWorkbench';
import { rowIdentity } from '@/views/workbench/WarehouseWorkbenchDisplay';
import ActionLink from '../../components/action-link.vue';
import { handleLabels, handleMenus, handlePage } from '../warehouse-flow';

/** 直接去办这张单；没有办理页权限时不显示 */
const props = defineProps<{ queue: WarehouseQueue; row: WarehouseRow; text?: boolean }>();
const auth = useAuthStore();
const page = computed(() => handlePage(props.queue, props.row));
const allowed = computed(() => canOpenPage(handleMenus[props.queue] || page.value.name, auth));
</script>

<template>
  <ActionLink v-if="allowed" :to="page" :label="handleLabels[queue]" :subject="rowIdentity(row)" :text="text" />
</template>
