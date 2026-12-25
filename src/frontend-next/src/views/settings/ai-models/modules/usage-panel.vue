<script setup lang="ts">
import { computed } from 'vue';
import type { ModelPage } from '@/api/ai-models';
import PagePanel from '@/components/page/page-panel.vue';
import type { AiUsage } from '@/types/outreach';
import { money, tokens } from '../model-display';

const props = defineProps<{ page: ModelPage }>();

const row = (label: string, read: (usage: AiUsage) => string | number) => ({
  label,
  today: read(props.page.usage_today),
  month: read(props.page.usage_30d)
});
const rows = computed(() => [
  row('调用', usage => usage.calls),
  row('失败', usage => usage.failed),
  row('输入', usage => tokens(usage.input_tokens)),
  row('输出', usage => tokens(usage.output_tokens)),
  row('花费', usage => money(usage.cost_usd, 4))
]);
</script>

<template>
  <PagePanel title="用量">
    <table class="usage">
      <thead>
        <tr>
          <th></th>
          <th>今天</th>
          <th>最近 30 天</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="item in rows" :key="item.label">
          <th scope="row">{{ item.label }}</th>
          <td>{{ item.today }}</td>
          <td>{{ item.month }}</td>
        </tr>
      </tbody>
    </table>
  </PagePanel>
</template>

<style scoped lang="scss">
.usage {
  width: 100%;
  border-collapse: collapse;

  th,
  td {
    height: 32px;
    border-bottom: 1px solid var(--erp-color-border);
    text-align: right;
  }

  th {
    color: var(--erp-color-text-secondary);
    font-weight: 400;
  }

  th:first-child {
    text-align: left;
  }

  td {
    font-weight: 600;
  }

  tbody tr:last-child > * {
    border-bottom: 0;
  }
}
</style>
