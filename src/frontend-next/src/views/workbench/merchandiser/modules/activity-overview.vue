<script setup lang="ts">
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import PagePanel from '@/components/page/page-panel.vue';
import type { MerchandiserSelection } from '@/types/merchandiserWorkbench';
import OptionSwitch from '../../components/option-switch.vue';
import RankList from '../../components/rank-list.vue';
import SectionState from '../../components/section-state.vue';
import StatTile from '../../components/stat-tile.vue';
import { periodOptions } from '../../components/workbench-text';
import { money, useActivity } from '../use-activity';

/** 跟单汇总：交期任务、包材采购额和供应商；默认插槽放在供应商排名旁边 */
const emit = defineEmits<{ select: [selection: MerchandiserSelection] }>();
defineSlots<{ default: () => unknown }>();
const {
  period,
  directoryOpen,
  expanded,
  currency,
  report,
  error,
  retry,
  periodTitle,
  range,
  ranks,
  hiddenCount,
  rankSummary,
  rankLabel,
  rankEmptyText,
  purchaseText
} = useActivity();

function openTasks() {
  emit('select', {
    category: 'period_tasks',
    period: period.value,
    title: `${periodTitle.value}交期任务`,
    unit: '张任务'
  });
}

function openPurchases() {
  emit('select', {
    category: 'period_purchases',
    period: period.value,
    title: `${periodTitle.value}已确认包材采购`,
    unit: '行'
  });
}

function openSupplier(id: string) {
  const supplier = report.value?.suppliers.find(item => item.id === id);
  if (!supplier) return;
  directoryOpen.value = false;
  emit('select', {
    category: 'supplier',
    title: `${supplier.name} · ${periodTitle.value}已确认包材采购`,
    period: period.value,
    supplier_id: supplier.id,
    unit: '行'
  });
}
</script>

<template>
  <PagePanel title="跟单汇总" :note="range">
    <template #actions>
      <OptionSwitch v-model="period" label="跟单汇总周期" :options="periodOptions" />
    </template>
    <SectionState v-if="error" :error="error" @retry="retry" />
    <SectionState v-else-if="!report" loading text="正在加载跟单汇总…" />
    <div v-else class="metrics">
      <StatTile clickable :title="`${periodTitle}交期任务`" @click="openTasks">
        <strong>
          {{ report.task_count }}
          <small>张</small>
        </strong>
        <template #notes>
          <span>{{ periodTitle }}到期</span>
          <span>含已完成任务</span>
        </template>
      </StatTile>
      <StatTile
        clickable
        class="quantities"
        title="已确认包材采购额"
        :disabled="report.purchase_order_count === null"
        @click="openPurchases"
      >
        <strong v-for="amount in report.amounts" :key="amount.currency">{{ money(amount) }}</strong>
        <strong v-if="!report.amounts.length">{{ purchaseText }}</strong>
        <template #notes>
          <span>
            {{ report.purchase_order_count === null ? '无查看权限' : `${report.purchase_order_count} 张采购单` }}
          </span>
          <span>按确认日期</span>
          <span v-if="report.unpriced_count" class="missing text-warning">{{ report.unpriced_count }} 行待计价</span>
          <span v-if="report.undated_count" class="missing text-warning">
            {{ report.undated_count }} 行缺确认日期，未归入周期
          </span>
        </template>
      </StatTile>
      <StatTile
        clickable
        title="活跃包材供应商"
        :disabled="report.supplier_count === null"
        @click="directoryOpen = true"
      >
        <strong>
          {{ report.supplier_count ?? '—' }}
          <small v-if="report.supplier_count !== null">家</small>
        </strong>
        <template #notes>
          <span>{{ report.supplier_count === null ? '无查看权限' : '有已确认采购记录' }}</span>
          <span>按供应商去重</span>
        </template>
      </StatTile>
    </div>
  </PagePanel>

  <div class="lower">
    <slot />
    <PagePanel title="包材供应商采购汇总" :note="range" class="factory-panel">
      <template v-if="report && report.amounts.length > 1" #actions>
        <OptionSwitch
          v-model="currency"
          label="供应商排名币种"
          :options="report.amounts.map(item => ({ value: item.currency, label: item.currency || '币种待核对' }))"
        />
      </template>
      <p class="mb-4px text-12px text-secondary">按已确认包材采购金额排序</p>
      <RankList v-if="ranks.length" clickable :items="ranks" @select="openSupplier" />
      <SectionState v-else :text="rankEmptyText" />
      <footer
        v-if="report && ranks.length"
        class="totals mt-8px flex flex-wrap items-center gap-8px border-t-1 border-line border-solid pt-10px"
      >
        <ElButton v-if="hiddenCount" link type="primary" :aria-expanded="expanded" @click="expanded = !expanded">
          {{ expanded ? '收起' : `查看其余 ${hiddenCount} 家` }}
        </ElButton>
        <span v-else class="text-secondary">{{ rankLabel }}</span>
        <b class="ml-auto font-600">{{ rankSummary }}</b>
      </footer>
      <p v-if="report?.unknown_supplier_count" class="mt-8px text-12px text-secondary">
        {{ report.unknown_supplier_count }} 行采购未关联供应商，未计入排名
      </p>
    </PagePanel>
  </div>

  <AppWindowDialog
    v-if="directoryOpen && report"
    :model-value="true"
    :title="`${periodTitle}活跃包材供应商`"
    :width="680"
    :min-width="300"
    :minimizable="false"
    @update:model-value="directoryOpen = $event"
  >
    <SectionState v-if="!report.suppliers.length" text="本期暂无包材供应商采购记录。" />
    <ul v-else class="directory">
      <li v-for="supplier in report.suppliers" :key="supplier.id">
        <button type="button" @click="openSupplier(supplier.id)">
          <strong class="font-500">{{ supplier.name }}</strong>
          <span class="text-secondary">{{ supplier.order_count }} 张采购单</span>
          <b class="text-right font-600">{{ supplier.amounts.map(money).join(' / ') || '待计价' }}</b>
        </button>
      </li>
    </ul>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.metrics,
.lower {
  display: grid;
  gap: 12px;
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.lower {
  align-items: start;
  grid-template-columns: repeat(2, minmax(0, 1fr));
}

@container (max-width: 760px) {
  .metrics,
  .lower {
    grid-template-columns: minmax(0, 1fr);
  }
}

.directory {
  margin: 0;
  padding: 0;
  list-style: none;

  li + li {
    border-top: 1px solid var(--erp-color-border);
  }

  button {
    display: grid;
    width: 100%;
    align-items: center;
    gap: 12px;
    padding: 10px 8px;
    color: inherit;
    background: transparent;
    text-align: left;
    cursor: pointer;
    grid-template-columns: minmax(0, 1fr) 110px minmax(120px, auto);

    &:hover {
      background: var(--erp-color-hover);
    }
  }
}
</style>
