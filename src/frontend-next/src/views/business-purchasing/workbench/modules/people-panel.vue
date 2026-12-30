<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import type { BizWorkbench } from '@/types/businessPurchasing';
import PagePanel from '@/components/page/page-panel.vue';
import RankList from '@/views/workbench/components/rank-list.vue';
import { wan } from '../overview';

/** 每个业务手上还有几张、多少货款没出；人多的时候只列前八个，剩下的合成一行 */
const props = defineProps<{ people: BizWorkbench['people']; linked: boolean }>();
const router = useRouter();
const SHOWN = 8;
const items = computed(() => {
  const most = Number(props.people[0]?.amount) || 1;
  const rest = props.people.length > SHOWN + 1 ? props.people.slice(SHOWN) : [];
  const shown = rest.length ? props.people.slice(0, SHOWN) : props.people;
  const rows = shown.map(row => ({
    key: row.id,
    name: row.name,
    note: `${row.orders} 张`,
    value: wan(Number(row.amount)),
    percent: (Number(row.amount) / most) * 100
  }));
  if (!rest.length) return rows;
  const amount = rest.reduce((sum, row) => sum + Number(row.amount), 0);
  const orders = rest.reduce((sum, row) => sum + row.orders, 0);
  const others = { key: '', name: `其他 ${rest.length} 人`, note: `${orders} 张`, value: wan(amount) };
  return [...rows, { ...others, percent: Math.min((amount / most) * 100, 100) }];
});
const open = (salesperson: string) =>
  salesperson && router.push({ name: 'biz-orders', query: { salesperson, status: 'ACTIVE' } });
</script>

<template>
  <PagePanel title="每人手上没出的货款">
    <RankList :items="items" :clickable="linked" @select="open" />
  </PagePanel>
</template>
