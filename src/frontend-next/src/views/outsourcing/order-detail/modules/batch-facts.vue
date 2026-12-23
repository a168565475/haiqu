<script setup lang="ts">
import PagePanel from '@/components/page/page-panel.vue';
import { useOrderDetailContext } from '../detail-context';

/** 批次单的原单资料 */
const { info } = useOrderDetailContext();
</script>

<template>
  <PagePanel class="batch-facts flex-none" title="原单资料">
    <dl class="facts-grid">
      <div v-for="fact in info" :key="fact.label" class="min-w-0 flex gap-8px">
        <dt class="w-72px flex-none text-secondary">{{ fact.label }}</dt>
        <dd class="min-w-0 truncate" :title="fact.value || '—'">{{ fact.value || '—' }}</dd>
      </div>
    </dl>
  </PagePanel>
</template>

<style scoped>
.facts-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 8px 24px;
}
</style>
