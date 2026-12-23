<script setup lang="ts">
import { computed } from 'vue';
import CellLink from '@/components/list/cell-link.vue';
import { safeHref } from '../presentation';

/** 接口给的地址核对过才做成链接，否则只显示文字 */
const props = defineProps<{ href: string; text: string }>();
const to = computed(() => safeHref(props.href));
</script>

<template>
  <CellLink v-if="to" :to="to" :text="text" />
  <strong v-else class="font-500">{{ text }}</strong>
</template>
