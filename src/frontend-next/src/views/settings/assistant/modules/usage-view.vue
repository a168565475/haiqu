<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { fetchAssistantUsage } from '@/api/assistant';
import { apiErrorMessage } from '@/utils/api-error';
import PagePanel from '@/components/page/page-panel.vue';
import type { AssistantUsage } from '@/types/assistant';

const usage = ref<AssistantUsage | null>(null);
const loading = ref(false);
const error = ref('');
const money = (value: string) => Number(value).toFixed(2);

async function load() {
  loading.value = true;
  error.value = '';
  try {
    usage.value = await fetchAssistantUsage();
  } catch (reason) {
    error.value = apiErrorMessage(reason, { fallback: '用量加载失败。' });
  } finally {
    loading.value = false;
  }
}

onMounted(load);
</script>

<template>
  <div v-loading="loading" class="flex-col gap-12px">
    <div v-if="error" class="flex-col items-start gap-8px">
      <ElAlert :title="error" type="error" :closable="false" show-icon />
      <ElButton @click="load">重试</ElButton>
    </div>
    <div v-if="usage" class="usage-columns">
      <PagePanel title="按人" note="最近 30 天" flush>
        <ElTable :data="usage.people" row-key="id" max-height="560" empty-text="还没有人用过">
          <ElTableColumn prop="name" label="员工" min-width="140" />
          <ElTableColumn prop="questions" label="提问次数" width="120" align="right" />
          <ElTableColumn label="花费（美元）" width="140" align="right">
            <template #default="{ row }">{{ money(row.cost_usd) }}</template>
          </ElTableColumn>
        </ElTable>
      </PagePanel>
      <PagePanel title="按天" note="最近 30 天" flush>
        <ElTable :data="usage.days" row-key="day" max-height="560" empty-text="还没有人用过">
          <ElTableColumn prop="day" label="日期" min-width="140" />
          <ElTableColumn prop="questions" label="提问次数" width="120" align="right" />
          <ElTableColumn label="花费（美元）" width="140" align="right">
            <template #default="{ row }">{{ money(row.cost_usd) }}</template>
          </ElTableColumn>
        </ElTable>
      </PagePanel>
    </div>
  </div>
</template>

<style scoped lang="scss">
.usage-columns {
  display: grid;
  align-items: start;
  gap: 14px;
  grid-template-columns: repeat(auto-fit, minmax(420px, 1fr));
}
</style>
