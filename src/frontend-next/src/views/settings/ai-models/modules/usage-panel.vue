<script setup lang="ts">
import { computed, ref } from 'vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { AiUsage } from '@/types/outreach';
import { money, tokens } from '../model-display';
import type { ModelModule } from '../use-ai-models';

/** 默认只看花了多少；次数、用量要看再展开 */
const props = defineProps<{ modules: ModelModule[] }>();
const opened = ref(false);
const DETAILS: Array<[string, (usage: AiUsage) => string | number]> = [
  ['调用次数', usage => usage.calls],
  ['失败', usage => usage.failed],
  ['输入', usage => tokens(usage.input_tokens)],
  ['输出', usage => tokens(usage.output_tokens)]
];

const rows = computed(() =>
  props.modules.flatMap(({ key, title, state }) => {
    const page = state.page.value;
    if (!page) return [];
    const row = (label: string, read: (usage: AiUsage) => string | number, detail: boolean) => ({
      key: `${key}-${label}`,
      label,
      detail,
      today: read(page.usage_today),
      month: read(page.usage_30d)
    });
    const cost = row(title, usage => money(usage.cost_cny), false);
    return opened.value ? [cost, ...DETAILS.map(([label, read]) => row(label, read, true))] : [cost];
  })
);
</script>

<template>
  <PagePanel title="花了多少">
    <template #actions>
      <ElButton link type="primary" :aria-expanded="opened" @click="opened = !opened">
        {{ opened ? '收起明细' : '展开明细' }}
      </ElButton>
    </template>
    <table class="usage">
      <thead>
        <tr>
          <th></th>
          <th>今天</th>
          <th>最近 30 天</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="item in rows" :key="item.key" :class="{ detail: item.detail }">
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
  max-width: 560px;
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

  .detail th {
    padding-left: 16px;
  }

  .detail td {
    font-weight: 400;
  }

  tbody tr:last-child > * {
    border-bottom: 0;
  }
}
</style>
