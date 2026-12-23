<script setup lang="ts">
import { computed } from 'vue';
import { formatDateTime } from '@/utils/format';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { WeeklyRow } from '@/types/outreach';
import { useWeeklyReport, weekLabel, weeklyKpis } from '../use-weekly-report';

const visible = defineModel<boolean>({ required: true });
const emit = defineEmits<{ search: [query: Record<string, string>]; generated: [] }>();

const { page, week, weeks, loading, busy, errorText, report, pick, generate } = useWeeklyReport(visible, () =>
  emit('generated')
);

const kpis = computed(() => (report.value ? weeklyKpis(report.value.stats.totals) : []));

const tables = [
  { key: 'country', label: '国家' },
  { key: 'company_type', label: '公司类型' },
  { key: 'product', label: '品类' },
  { key: 'source', label: '来源' }
] as const;

const rate = (row: WeeklyRow) =>
  row.contacted_4w ? `${((row.replies_4w / row.contacted_4w) * 100).toFixed(0)}%` : '—';
</script>

<template>
  <AppWindowDialog v-model="visible" title="每周简报" :width="1200" fullscreen>
    <div v-loading="loading" class="min-h-200px flex-col gap-16px">
      <div class="flex-y-center gap-12px">
        <ElSelect v-model="week" class="w-168px!" aria-label="选择哪一周" @change="pick">
          <ElOption v-for="item in weeks" :key="item" :value="item" :label="weekLabel(item)" />
        </ElSelect>
        <span v-if="report" class="text-secondary">{{ formatDateTime(report.updated_at) }} 生成</span>
        <ElButton
          v-if="page?.can_generate"
          class="ml-auto"
          :type="report ? undefined : 'primary'"
          :loading="busy"
          @click="generate"
        >
          {{ report ? '重新生成' : '生成' }}
        </ElButton>
      </div>

      <ElAlert v-if="errorText" type="error" show-icon :closable="false" :title="errorText" />
      <ElEmpty v-if="page && !report" description="还没有简报" :image-size="64" />

      <template v-if="report">
        <dl class="grid grid-cols-4 gap-12px xl:grid-cols-8">
          <div v-for="item in kpis" :key="item.label">
            <dt class="text-secondary">{{ item.label }}</dt>
            <dd class="text-20px font-600 leading-28px" :class="item.tone">{{ item.value }}</dd>
            <dd class="text-12px text-secondary">{{ item.note }}</dd>
          </div>
        </dl>

        <ElAlert v-if="report.error" :title="report.error" type="warning" show-icon :closable="false" />

        <div class="two-columns">
          <section>
            <h3>AI 总结</h3>
            <p>{{ report.summary_zh || '—' }}</p>
            <ul v-if="report.findings.length" class="mt-8px list-disc pl-18px">
              <li v-for="(line, index) in report.findings" :key="index">{{ line }}</li>
            </ul>
          </section>
          <section>
            <h3>下周去哪搜</h3>
            <ul v-if="report.next_searches.length" class="flex-col gap-10px">
              <li v-for="(item, index) in report.next_searches" :key="index">
                <div class="flex-y-center gap-10px">
                  <strong class="font-600">{{ item.market }}</strong>
                  <span>{{ item.product }}</span>
                  <span class="text-secondary">{{ item.buyer_type }}</span>
                  <ElButton
                    class="ml-auto"
                    size="small"
                    type="primary"
                    plain
                    @click="emit('search', { market: item.market, product: item.product, buyer_type: item.buyer_type })"
                  >
                    去搜索
                  </ElButton>
                </div>
                <p class="text-secondary">{{ item.reason_zh }}</p>
              </li>
            </ul>
            <p v-else class="text-secondary">—</p>
          </section>
        </div>

        <section v-if="report.stats.hot_replies.length">
          <h3>有兴趣 / 提问的客户</h3>
          <ul class="flex-col gap-6px">
            <li v-for="(item, index) in report.stats.hot_replies" :key="index" class="flex flex-wrap gap-x-10px">
              <strong class="font-600">{{ item.company }}</strong>
              <span class="text-secondary">{{ item.country }} · {{ item.label }}</span>
              <span>{{ item.summary_zh }}</span>
            </li>
          </ul>
        </section>

        <div class="two-columns">
          <section v-for="table in tables" :key="table.key">
            <h3>按{{ table.label }}</h3>
            <ElTable :data="report.stats.breakdown[table.key]" empty-text="没有数据">
              <ElTableColumn :label="table.label" prop="key" min-width="140" show-overflow-tooltip />
              <ElTableColumn label="新开发" prop="contacted" width="72" align="right" />
              <ElTableColumn label="回信" prop="replies" width="60" align="right" />
              <ElTableColumn label="有兴趣" prop="hot" width="72" align="right" />
              <ElTableColumn label="近 4 周回信率" width="128" align="right">
                <template #default="{ row }">
                  {{ rate(row) }}
                  <span class="text-secondary">({{ row.replies_4w }}/{{ row.contacted_4w }})</span>
                </template>
              </ElTableColumn>
            </ElTable>
          </section>
        </div>
      </template>
    </div>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
h3 {
  margin-bottom: 8px;
  font-size: 15px;
  font-weight: 600;
}

.two-columns {
  display: grid;
  gap: 20px 32px;
  grid-template-columns: repeat(2, minmax(0, 1fr));
}
</style>
