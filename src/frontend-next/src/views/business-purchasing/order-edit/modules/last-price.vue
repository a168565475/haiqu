<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import { fetchLastPrices } from '@/api/businessPurchasing';
import { formatDate } from '@/utils/format';
import type { LastPrices } from '@/types/businessPurchasing';

/** 同一个品名上次多少钱；悬停看最近几次和别家的 */
const props = defineProps<{ name: string; supplier: string | null; orderId: string }>();
const found = ref<LastPrices>({ same_supplier: [], others: [] });
let latest = 0;
let timer: ReturnType<typeof setTimeout> | undefined;

watch(
  () => [props.name.trim(), props.supplier] as const,
  ([name, supplier]) => {
    clearTimeout(timer);
    latest += 1;
    const request = latest;
    found.value = { same_supplier: [], others: [] };
    if (!name) return;
    timer = setTimeout(async () => {
      try {
        const result = await fetchLastPrices({
          product_name: name,
          supplier: supplier || undefined,
          exclude_order: props.orderId || undefined
        });
        if (request === latest) found.value = result;
      } catch {
        // 查不到上次价不影响录单
      }
    }, 400);
  },
  { immediate: true }
);

const price = (value: string) => value.replace(/0{1,2}$/, '');
const last = computed(() => found.value.same_supplier[0]);
const groups = computed(() =>
  [
    { label: '这家', rows: found.value.same_supplier },
    { label: props.supplier ? '别家' : '最近', rows: found.value.others }
  ].filter(group => group.rows.length)
);
</script>

<template>
  <ElTooltip v-if="groups.length" placement="left">
    <span data-testid="last-price">{{ last ? price(last.unit_price) : supplier ? '看别家' : '看最近的' }}</span>
    <template #content>
      <div v-for="group in groups" :key="group.label">
        <strong>{{ group.label }}</strong>
        <p v-for="(row, index) in group.rows" :key="index">
          {{ formatDate(row.signed_on) }} {{ row.supplier_name }} {{ price(row.unit_price)
          }}{{ row.taxed ? '含税' : '不含税' }} {{ row.color }} {{ row.order_no ?? '' }}
        </p>
      </div>
    </template>
  </ElTooltip>
  <span v-else>—</span>
</template>
