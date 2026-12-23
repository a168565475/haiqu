<script setup lang="ts">
import type { RouteLocationRaw } from 'vue-router';
import CellLink from '@/components/list/cell-link.vue';

/** 逐笔明细里的单号：有页面的跳转，只有窗口的打开窗口，都没有就是文字 */
defineProps<{ text: string; to?: RouteLocationRaw | null; openable?: boolean }>();
const emit = defineEmits<{ open: [] }>();
</script>

<template>
  <CellLink v-if="to" :to="to" :text="text" />
  <ElButton v-else-if="openable" link type="primary" :title="text" @click="emit('open')">{{ text }}</ElButton>
  <span v-else>{{ text || '—' }}</span>
</template>
