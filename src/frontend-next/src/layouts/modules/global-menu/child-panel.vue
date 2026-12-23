<script setup lang="ts">
import { SimpleScrollbar } from '@sa/materials';
import type { ErpMenu } from '../../use-erp-menu';
import MenuLinks from './menu-links.vue';

/** 当前模块的页面单独占一栏 */
const props = defineProps<{ menu: ErpMenu }>();
const { shownModule, sections, activeItemKey } = props.menu;
</script>

<template>
  <section class="h-full flex-col bg-surface text-ink" :aria-label="`${shownModule?.label}菜单`">
    <h2 class="shrink-0 px-20px pb-8px pt-16px text-15px font-600">{{ shownModule?.label }}</h2>
    <SimpleScrollbar class="min-h-0 flex-1">
      <div class="px-8px pb-12px">
        <MenuLinks :sections="sections" :active-item-key="activeItemKey" @select="menu.resetToActiveModule()" />
      </div>
    </SimpleScrollbar>
  </section>
</template>
