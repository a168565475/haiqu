<script setup lang="ts">
import { computed } from 'vue';
import type { RouteLocationRaw } from 'vue-router';
import { useRouter } from 'vue-router';
import type { BizWorkbench, WorkbenchStepKey } from '@/types/businessPurchasing';
import PagePanel from '@/components/page/page-panel.vue';
import { wan } from '../overview';

/** 卡在哪一步：七步各等着几张，点了去看是哪几张；下面是等着人批、等着付的钱 */
const props = defineProps<{ data: BizWorkbench; linked: boolean }>();
const router = useRouter();
const STEPS: { key: WorkbenchStepKey; label: string; query: Record<string, string> }[] = [
  { key: 'supplier', label: '选供应商', query: { stage: 'NO_SUPPLIER' } },
  { key: 'contract', label: '出合同', query: { stage: 'NO_CONTRACT' } },
  { key: 'signed', label: '盖章', query: { stage: 'TO_SIGN' } },
  { key: 'review', label: '审核', query: { stage: 'TO_REVIEW' } },
  { key: 'pay', label: '付款', query: { stage: 'PAYABLE' } },
  { key: 'ship', label: '出货', query: { status: 'ACTIVE' } },
  { key: 'invoice', label: '收票', query: { invoice: 'MISSING', status: 'ACTIVE' } }
];
const most = computed(() => Math.max(1, ...Object.values(props.data.waiting)));
const money = computed(() => {
  const { payments, refunds } = props.data;
  return [
    { label: '付款等审批', ...payments.pending, to: { name: 'biz-payments', query: { status: 'PENDING' } } },
    { label: '批了等付款', ...payments.approved, to: { name: 'biz-payments', query: { status: 'APPROVED' } } },
    { label: '样品费该退', ...refunds, to: { name: 'biz-samples', query: { refund: 'WAITING' } } }
  ].filter(row => row.count);
});
const open = (to: RouteLocationRaw) => router.push(to);
</script>

<template>
  <PagePanel title="卡在哪一步">
    <button
      v-for="step in STEPS"
      :key="step.key"
      type="button"
      class="step"
      :disabled="!data.waiting[step.key] || !linked"
      @click="open({ name: 'biz-orders', query: step.query })"
    >
      <span>{{ step.label }}</span>
      <span class="track" aria-hidden="true">
        <i :style="{ width: `${(data.waiting[step.key] / most) * 100}%` }"></i>
      </span>
      <b :class="{ 'is-zero': !data.waiting[step.key] }">{{ data.waiting[step.key] }}</b>
    </button>
    <ul v-if="money.length">
      <li v-for="row in money" :key="row.label">
        <button type="button" @click="open(row.to)">
          <span>{{ row.label }}</span>
          <span class="ml-auto">{{ row.count }} 笔</span>
          <b>{{ wan(Number(row.amount)) }}</b>
        </button>
      </li>
    </ul>
  </PagePanel>
</template>

<style scoped lang="scss">
button {
  width: 100%;
  background: transparent;
  color: inherit;
  cursor: pointer;
  text-align: left;

  &:hover:not(:disabled) {
    color: var(--erp-color-selected-text);
  }

  &:disabled {
    cursor: default;
  }
}

.step {
  display: grid;
  align-items: center;
  gap: 12px;
  grid-template-columns: 60px minmax(0, 1fr) 36px;
  padding: 7px 0;
  line-height: 20px;

  b {
    font-size: 16px;
    font-weight: 600;
    text-align: right;
  }

  .is-zero {
    color: var(--erp-color-text-muted);
    font-weight: 400;
  }
}

.track {
  height: 8px;
  overflow: hidden;
  border-radius: 4px;
  background: var(--erp-color-neutral-hover);

  i {
    display: block;
    height: 100%;
    border-radius: inherit;
    background: var(--erp-color-brand);
  }
}

ul {
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px solid var(--erp-color-border);

  button {
    display: flex;
    gap: 12px;
    padding: 5px 0;
    line-height: 20px;
  }

  b {
    min-width: 60px;
    font-weight: 600;
    text-align: right;
  }
}
</style>
