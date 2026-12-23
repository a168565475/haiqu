<script setup lang="ts">
import { computed } from 'vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { SendSettingsPage } from '@/types/outreach';

const props = defineProps<{ page: SendSettingsPage }>();

const numbers = computed(() => [
  { label: '已发', value: props.page.today.sent },
  { label: '上限', value: props.page.today.limit },
  { label: '还能发', value: props.page.today.remaining },
  { label: '排队中', value: props.page.queued }
]);
const usagePercent = computed(() => {
  const { sent, limit } = props.page.today;
  return limit ? Math.min(100, Math.round((sent / limit) * 100)) : 0;
});
</script>

<template>
  <PagePanel title="今天">
    <dl class="grid grid-cols-4 mb-16px gap-8px">
      <div v-for="item in numbers" :key="item.label">
        <dt class="text-secondary">{{ item.label }}</dt>
        <dd class="text-20px font-600 leading-28px">{{ item.value }}</dd>
      </div>
    </dl>
    <ElProgress :percentage="usagePercent" :stroke-width="10" />
  </PagePanel>
</template>
