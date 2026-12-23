<script setup lang="ts">
import { computed } from 'vue';
import { useRoute } from 'vue-router';
import { useThemeStore } from '@/store/modules/theme';
import type { ErpMenu } from '../../use-erp-menu';
import { moduleIcon } from '../global-menu/module-icons';

const props = defineProps<{ menu: ErpMenu }>();
const { activeModuleKey } = props.menu;

const themeStore = useThemeStore();
const route = useRoute();
const items = computed<ReadonlyArray<{ label: string; to?: string }>>(() => {
  const { breadcrumbs, headerTitle } = route.meta;
  if (breadcrumbs?.length) return breadcrumbs;
  return (headerTitle ?? '')
    .split('/')
    .map(label => ({ label: label.trim() }))
    .filter(item => item.label);
});
</script>

<template>
  <ElBreadcrumb v-if="items.length" class="min-w-0 truncate">
    <ElBreadcrumbItem v-for="(item, index) in items" :key="item.label" :to="item.to">
      <span class="inline-flex items-center gap-6px">
        <ElIcon v-if="index === 0 && activeModuleKey && themeStore.breadcrumbIcon" :size="16">
          <component :is="moduleIcon(activeModuleKey)" />
        </ElIcon>
        {{ item.label }}
      </span>
    </ElBreadcrumbItem>
  </ElBreadcrumb>
</template>
