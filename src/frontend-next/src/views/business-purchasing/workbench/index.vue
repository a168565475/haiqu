<script setup lang="ts">
import { computed, ref } from 'vue';
import { useRouter } from 'vue-router';
import { Plus } from '@element-plus/icons-vue';
import { fetchBizWorkbench } from '@/api/businessPurchasing';
import { onPageReturn } from '@/composables/usePageActive';
import { formatQuantity } from '@/utils/format';
import { useAuthStore } from '@/stores/auth';
import PagePanel from '@/components/page/page-panel.vue';
import PageState from '@/components/page/page-state.vue';
import LineChart from '@/views/workbench/components/line-chart.vue';
import { useRequest } from '@/views/workbench/components/use-request';
import { useBizAccess } from '../shared/biz-access';
import type { PeriodKey } from './overview';
import { periodsOf, wan } from './overview';
import MoneyPanel from './modules/money-panel.vue';
import PeoplePanel from './modules/people-panel.vue';
import PeriodStrip from './modules/period-strip.vue';
import PlanTimeline from './modules/plan-timeline.vue';
import WaitingPanel from './modules/waiting-panel.vue';

const router = useRouter();
const auth = useAuthStore();
const can = useBizAccess();
const {
  data: summary,
  error,
  retry,
  refresh
} = useRequest([() => auth.identityGeneration], fetchBizWorkbench, '加载采购工作台');
onPageReturn(refresh);

const chosen = ref<PeriodKey>('main');
const periods = computed(() => (summary.value ? periodsOf(summary.value) : []));
const period = computed(() => periods.value.find(row => row.key === chosen.value));
const main = computed(() => periods.value.find(row => row.key === 'main'));
const late = computed(() => periods.value.find(row => row.key === 'late'));
const WHO = { OWN: '你手上', TEAM: '你和你团队手上', ALL: '一共' };
/** 只有登记付款权限的财务看得到数，打不开订单 */
const linked = computed(() => can('view_bizorder'));
const months = computed(
  () =>
    summary.value?.months.map(row => ({
      name: `${Number(row.month.slice(5))}月`,
      value: Number(row.amount) / 10_000,
      note: row.month
    })) ?? []
);
</script>

<template>
  <PageState :loading="!summary" :error="error" error-title="采购工作台加载失败" @retry="retry">
    <section v-if="summary" class="biz-workbench h-full overflow-auto" aria-label="采购工作台">
      <header class="mb-12px flex flex-wrap items-center gap-x-16px gap-y-8px">
        <h1 class="text-20px font-600 leading-28px">采购工作台</h1>
        <p class="summary">
          {{ WHO[summary.scope] }}有
          <b>{{ summary.active }}</b>
          张在办
          <template v-if="main?.orders">
            ，{{ main.label }}要出
            <b>{{ main.orders }}</b>
            张、数量
            <b>{{ formatQuantity(main.quantity) }}</b>
            ，要付
            <b>{{ wan(main.bills) }}</b>
          </template>
          <span v-if="late?.orders" class="text-danger">
            ，
            <b>{{ late.orders }}</b>
            张过了交期
          </span>
        </p>
        <ElButton
          v-if="can('change_bizorder')"
          class="ml-auto"
          type="primary"
          :icon="Plus"
          @click="router.push({ name: 'biz-order-create' })"
        >
          新建订单
        </ElButton>
      </header>

      <section class="plan" aria-label="出货和付款">
        <PeriodStrip v-model="chosen" :periods="periods" />
        <PlanTimeline
          v-if="summary.goods.length || summary.bills.length"
          :data="summary"
          :until="period?.until ?? null"
          :linked="linked"
        />
        <p v-else class="p-32px text-center text-secondary">没有要出的货，也没有要付的钱</p>
      </section>

      <div class="panels" :class="{ 'is-own': !summary.people.length }">
        <MoneyPanel :data="summary" :linked="linked" />
        <div class="grid gap-12px">
          <WaitingPanel :data="summary" :linked="linked" />
          <PagePanel title="每月签约金额">
            <LineChart label="近十二个月每月签约金额，单位万元" unit="万元" :points="months" />
          </PagePanel>
        </div>
        <PeoplePanel v-if="summary.people.length" :people="summary.people" :linked="linked" />
      </div>
    </section>
  </PageState>
</template>

<style scoped lang="scss">
.biz-workbench {
  container-type: inline-size;
}

.summary {
  font-size: 15px;
  line-height: 24px;

  // 模板换行带进来的空格去掉，数字紧挨着字
  word-spacing: -0.2em;

  b {
    font-weight: 600;
  }
}

.plan {
  overflow: hidden;
  border: 1px solid var(--erp-color-border);
  border-radius: var(--erp-radius-surface);
  background: var(--erp-color-surface);
}

.panels {
  display: grid;
  align-items: start;
  gap: 12px;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  margin-top: 12px;

  &.is-own {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@container (max-width: 900px) {
  .panels,
  .panels.is-own {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
