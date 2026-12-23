<script setup lang="ts">
import { useNow } from '@vueuse/core';
import { Loading } from '@element-plus/icons-vue';
import type { AssistantMessage } from '@/types/outreach';
import { elapsed } from '../assistant-display';

/** 单独成组件，每秒只重画这一行 */
defineProps<{ message: AssistantMessage }>();
const now = useNow({ interval: 1000 });
</script>

<template>
  <p class="flex-y-center gap-8px text-secondary" role="status">
    <ElIcon class="is-loading"><Loading /></ElIcon>
    {{ message.status_label }} · {{ elapsed(message, now.getTime()) }}
  </p>
</template>
