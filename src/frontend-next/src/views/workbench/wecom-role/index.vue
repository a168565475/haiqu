<script setup lang="ts">
import { computed } from 'vue';
import { useAuthStore } from '@/stores/auth';
import { workbenchRole } from '@/views/workbench/wecomCardRoles';
import WarehouseCard from '../wecom-warehouse/modules/warehouse-card.vue';
import RecordList from './modules/record-list.vue';
import RoleCard from './modules/role-card.vue';

/** 企业微信岗位待办：不带 metric 是小卡片，带 metric 是这一项的清单 */
defineProps<{ metric?: string }>();
const auth = useAuthStore();
const kind = computed(() => workbenchRole(auth.user));
</script>

<template>
  <RecordList v-if="metric" :key="`${kind}/${metric}`" :kind="kind" :metric="metric" />
  <WarehouseCard v-else-if="kind === 'warehouse'" />
  <RoleCard v-else :kind="kind" />
</template>
