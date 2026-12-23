<script setup lang="ts">
import { computed, ref } from 'vue';
import { getDirectorActivity } from '@/api/workshopDirectorWorkbench';
import PagePanel from '@/components/page/page-panel.vue';
import type { DirectorPeriod, DirectorSelection, DirectorWorkshop } from '@/types/workshopDirectorWorkbench';
import { amount, workshopName } from '@/views/workbench/WorkshopDirectorDisplay';
import OptionSwitch from '../../components/option-switch.vue';
import SectionState from '../../components/section-state.vue';
import { useRequest } from '../../components/use-request';
import { periodName, periodOptions } from '../../components/workbench-text';

/** 本期报工（装配看成品入库）汇总 */
const props = defineProps<{ workshop: DirectorWorkshop }>();
const emit = defineEmits<{ select: [selection: DirectorSelection] }>();
const period = ref<DirectorPeriod>('month');
const {
  data: result,
  error,
  retry
} = useRequest(
  [period],
  async signal => (await getDirectorActivity(props.workshop, period.value, 1, signal, 1)).data,
  '加载车间汇总'
);

const assembly = computed(() => props.workshop === 'ASSEMBLY');
const recordName = computed(() => (assembly.value ? '入库' : '报工'));
const totals = computed(() => {
  const data = result.value;
  if (!data) return [];
  return assembly.value
    ? [
        { label: '涉及任务', value: `${data.task_count} 张` },
        { label: '入库记录', value: `${data.record_count} 笔` }
      ]
    : [
        { label: '报工记录', value: `${data.record_count} 笔` },
        { label: '报工天数', value: `${data.day_count} 天` }
      ];
});

function openRecords() {
  const title = `${periodName(period.value)}${workshopName[props.workshop]}${recordName.value}记录`;
  emit('select', { kind: 'records', period: period.value, title });
}
</script>

<template>
  <PagePanel :title="`${workshopName[workshop]}${recordName}汇总`" class="director-activity">
    <template #actions>
      <OptionSwitch v-model="period" :label="`${recordName}统计周期`" :options="periodOptions" />
    </template>
    <SectionState v-if="error" :error="error" @retry="retry" />
    <SectionState v-else-if="!result" loading text="正在加载汇总…" />
    <template v-else>
      <p class="text-12px text-secondary">{{ result.start_date }} 至 {{ result.end_date }}</p>
      <SectionState v-if="!result.available" :text="`当前账号没有查看${recordName}记录的权限。`" />
      <template v-else>
        <p class="mt-12px font-500">{{ assembly ? '成品入库数量' : '有报工的生产任务' }}</p>
        <div class="kpi-values">
          <template v-if="assembly">
            <strong v-for="item in result.quantities" :key="item.unit">
              {{ amount(item.quantity) }}
              <small>{{ item.unit }}</small>
            </strong>
            <strong v-if="!result.quantities.length">{{ result.record_count ? '—' : '0' }}</strong>
          </template>
          <strong v-else>
            {{ result.task_count }}
            <small>张</small>
          </strong>
        </div>
        <dl class="mt-8px flex flex-wrap gap-x-24px gap-y-4px">
          <div v-for="item in totals" :key="item.label" class="flex gap-8px">
            <dt class="text-secondary">{{ item.label }}</dt>
            <dd class="font-600">{{ item.value }}</dd>
          </div>
        </dl>
        <footer class="mt-10px border-t-1 border-line border-solid pt-10px text-right">
          <ElButton link type="primary" @click="openRecords">查看记录</ElButton>
        </footer>
      </template>
    </template>
  </PagePanel>
</template>

<style scoped lang="scss">
.kpi-values {
  display: flex;
  flex-wrap: wrap;
  gap: 0 20px;

  strong {
    font-size: 26px;
    font-weight: 600;
    line-height: 34px;
  }

  small {
    color: var(--erp-color-text-secondary);
    font-size: 12px;
    font-weight: 400;
  }
}
</style>
