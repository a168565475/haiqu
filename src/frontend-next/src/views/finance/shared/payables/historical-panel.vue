<script setup lang="ts">
import { computed } from 'vue';
import { useRouter } from 'vue-router';
import { listHistoricalPayables } from '@/api/financeHistoricalPayables';
import { useAuthStore } from '@/stores/auth';
import type { HistoricalPayableLine, HistoricalPayableList } from '@/types/financeHistoricalPayables';
import { ledgerMoney } from '../../supplierLedgerDisplay';
import PanelTable from '../panel-table.vue';
import { usePanelList } from '../use-panel-list';

/** 旧账表里的历史货款，只供查对，不能付款 */
const props = defineProps<{ factoriesOnly?: boolean; query: string }>();
const emit = defineEmits<{ clearSearch: [] }>();

const router = useRouter();
const auth = useAuthStore();
const canViewLedger = computed(
  () => auth.user?.is_superuser === true || auth.hasPermission('finance.view_supplierledger')
);
const priceBasisLabels = { O: '逐行计价', AA: '整单计价' };
const countFormat = new Intl.NumberFormat('zh-CN');

const { rows, meta, total, page, pageSize, loading, error, reload, changePage } = usePanelList<
  HistoricalPayableLine,
  HistoricalPayableList
>({
  watch: () => [props.query, props.factoriesOnly],
  fetch: (nextPage, signal) => listHistoricalPayables(nextPage, props.query, signal, props.factoriesOnly),
  errorText: '历史货款加载失败。'
});

/** 原表金额可能多于两位小数，保留原数，只去掉补位的零 */
const sourceAmount = (value: string) => ledgerMoney(value.replace(/(\.\d{2}\d*?)0+$/, '$1'));
const basisText = (value: HistoricalPayableLine['price_basis']) => (value ? priceBasisLabels[value] : '—');
</script>

<template>
  <section
    class="history-sheet min-h-0 flex-col flex-1"
    :aria-label="factoriesOnly ? '外发应付历史货款' : '采购应付历史货款'"
  >
    <header class="flex-y-center flex-wrap gap-16px px-20px pb-12px">
      <span v-if="meta" class="text-secondary">
        {{ countFormat.format(meta.party_count) }} 家往来单位 · {{ countFormat.format(meta.total) }} 行
      </span>
      <div class="history-total flex items-baseline gap-8px" aria-live="polite">
        <span class="text-secondary">{{ query ? '查询合计（元）' : '历史货款合计（元）' }}</span>
        <strong class="text-16px font-600 tabular-nums">{{ meta ? ledgerMoney(meta.amount_total) : '—' }}</strong>
      </div>
      <ElButton
        v-if="canViewLedger"
        class="ml-auto"
        link
        type="primary"
        @click="router.push({ name: 'finance-supplier-ledger' })"
      >
        查看原表期末余额
      </ElButton>
    </header>
    <PanelTable
      :rows="rows"
      :total="total"
      :page="page"
      :page-size="pageSize"
      :loading="loading"
      :error="error"
      error-title="历史货款加载失败"
      @retry="reload"
      @update:page="changePage"
    >
      <ElTableColumn prop="party_name" label="往来单位" min-width="180" fixed="left" show-overflow-tooltip />
      <ElTableColumn prop="task_number" label="生产任务单号" min-width="135" show-overflow-tooltip />
      <ElTableColumn prop="business_date" label="收货日期" width="112" />
      <ElTableColumn label="历史货款（元）" min-width="140" align="right" show-overflow-tooltip>
        <template #default="{ row }">{{ sourceAmount(row.amount) }}</template>
      </ElTableColumn>
      <ElTableColumn prop="document_number" label="原单号" min-width="110" show-overflow-tooltip />
      <ElTableColumn prop="item_name" label="品名" min-width="120" show-overflow-tooltip />
      <ElTableColumn prop="specification" label="规格" min-width="130" show-overflow-tooltip />
      <ElTableColumn prop="quantity" label="原表数量" width="100" align="right" show-overflow-tooltip />
      <ElTableColumn prop="unit_price" label="原表单价" width="112" align="right" show-overflow-tooltip />
      <ElTableColumn label="计价依据" width="96">
        <template #default="{ row }">{{ basisText(row.price_basis) }}</template>
      </ElTableColumn>
      <ElTableColumn prop="source_row" label="原表行" width="85" align="right" />
      <template #empty>
        <strong class="text-ink font-600">{{ query ? '没有匹配的历史货款' : '暂无历史货款' }}</strong>
        <ElButton v-if="query" @click="emit('clearSearch')">清除筛选</ElButton>
      </template>
    </PanelTable>
  </section>
</template>
