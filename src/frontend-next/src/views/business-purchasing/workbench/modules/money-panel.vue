<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import type { BizWorkbench } from '@/types/businessPurchasing';
import PagePanel from '@/components/page/page-panel.vue';
import RankList from '@/views/workbench/components/rank-list.vue';
import { owingBySupplier, wan } from '../overview';

/** 应付：在办的订单一共要付多少、付了多少、还欠多少，欠哪几家的多 */
const props = defineProps<{ data: BizWorkbench; linked: boolean }>();
const router = useRouter();
const money = computed(() => {
  const { payable, paid, in_flight: applied, owing } = props.data.money;
  return { payable: Number(payable), paid: Number(paid), applied: Number(applied), owing: Number(owing) };
});
const share = (value: number) => (money.value.payable > 0 ? `${(value / money.value.payable) * 100}%` : '0');
const suppliers = computed(() => {
  const rows = owingBySupplier(props.data.bills).slice(0, 5);
  return rows.map(row => ({
    key: row.key,
    name: row.name,
    note: `${row.orders.size} 张`,
    value: wan(row.amount),
    percent: (row.amount / rows[0].amount) * 100
  }));
});
const open = (supplier: string) =>
  supplier && router.push({ name: 'biz-orders', query: { supplier, status: 'ACTIVE' } });
</script>

<template>
  <PagePanel title="应付">
    <p class="owing">
      <small>还欠</small>
      <b>{{ wan(money.owing) }}</b>
    </p>
    <div class="track" aria-hidden="true">
      <i class="is-paid" :style="{ width: share(money.paid) }"></i>
      <i class="is-applied" :style="{ width: share(money.applied) }"></i>
    </div>
    <dl>
      <div>
        <dt>应付</dt>
        <dd>{{ wan(money.payable) }}</dd>
      </div>
      <div>
        <dt class="is-paid">已付</dt>
        <dd>{{ wan(money.paid) }}</dd>
      </div>
      <div>
        <dt class="is-applied">申请中</dt>
        <dd>{{ wan(money.applied) }}</dd>
      </div>
    </dl>
    <p v-if="data.money.unrecorded" class="note">{{ data.money.unrecorded }} 张旧合同没登记过付款，按还没付算</p>
    <template v-if="data.sees_supplier && suppliers.length">
      <h3>欠得多的供应商</h3>
      <RankList :items="suppliers" :clickable="linked" @select="open" />
    </template>
  </PagePanel>
</template>

<style scoped lang="scss">
.owing {
  display: flex;
  align-items: baseline;
  gap: 8px;

  b {
    font-size: 28px;
    font-weight: 600;
    line-height: 36px;
  }
}

small,
dt,
.note {
  color: var(--erp-color-text-secondary);
  font-size: 12px;
}

.track {
  display: flex;
  gap: 2px;
  height: 8px;
  margin: 8px 0 10px;
  overflow: hidden;
  border-radius: 4px;
  background: var(--erp-color-neutral-hover);

  i {
    height: 100%;
  }
}

i.is-paid,
dt.is-paid::before {
  background: var(--erp-color-brand);
}

i.is-applied,
dt.is-applied::before {
  background: var(--erp-color-brand-light-5);
}

dl {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 20px;

  div {
    display: flex;
    align-items: baseline;
    gap: 6px;
  }

  dt[class]::before {
    display: inline-block;
    width: 8px;
    height: 8px;
    margin-right: 5px;
    border-radius: 2px;
    content: '';
  }

  dd {
    font-variant-numeric: tabular-nums;
    font-weight: 600;
  }
}

.note {
  margin-top: 8px;
}

h3 {
  margin-top: 14px;
  font-weight: 600;
  line-height: 24px;
}
</style>
