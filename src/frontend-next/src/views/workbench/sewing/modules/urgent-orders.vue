<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import PagePanel from '@/components/page/page-panel.vue';
import type { SewingUrgentRow, SewingWorkbenchOverview } from '@/types/sewingOutsourcingWorkbench';
import ActionLink from '../../components/action-link.vue';
import { dayTag, dayTone } from '../../components/plan-pages';
import SectionState from '../../components/section-state.vue';
import UrgentRow from '../../components/urgent-row.vue';

/** 到了日期还没发料、还没回齐的外协单 */
const props = defineProps<{ overview: SewingWorkbenchOverview }>();
const router = useRouter();
const rows = computed(() => props.overview.urgent ?? []);
const daysOf = (row: SewingUrgentRow) =>
  Math.round((Date.parse(row.date) - Date.parse(props.overview.as_of)) / 86_400_000);
const orderPage = (row: SewingUrgentRow) => ({ name: 'workshop-outsourcing-tube-detail', params: { id: row.id } });
const note = (row: SewingUrgentRow) =>
  [row.action === 'send' ? '该发料' : '该回货', row.factories.join('、'), row.order_number].filter(Boolean).join(' · ');
</script>

<template>
  <PagePanel title="先跟这几张" note="日期早的在前" class="urgent-orders" flush>
    <UrgentRow
      v-for="row in rows"
      :key="row.id + row.action"
      :tag="dayTag(daysOf(row))"
      :tone="dayTone(daysOf(row))"
      :title="[row.task_number, row.product_name].filter(Boolean).join(' ')"
      :note="note(row)"
      @open="router.push(orderPage(row))"
    >
      <template #action><ActionLink :to="orderPage(row)" label="去看" :subject="row.order_number" /></template>
    </UrgentRow>
    <SectionState v-if="!rows.length" text="没有到期要跟的外协单。" />
  </PagePanel>
</template>
