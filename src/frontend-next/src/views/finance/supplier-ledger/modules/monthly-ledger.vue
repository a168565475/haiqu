<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue';
import { useRoute } from 'vue-router';
import { ArrowLeft, Download } from '@element-plus/icons-vue';
import { downloadSupplierLedgerStatement } from '@/api/financeSupplierLedger';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import type {
  SupplierLedgerEntry,
  SupplierSettlementDraft,
  SupplierSettlementKind
} from '@/types/financeSupplierLedger';
import ListNotice from '../../shared/list-notice.vue';
import NoAccess from '../../shared/no-access.vue';
import AdjustmentDialog from '../../shared/payables/adjustment-dialog.vue';
import InvoiceDialog from '../../shared/payables/invoice-dialog.vue';
import SettlementDetail from '../../shared/settlement/settlement-detail.vue';
import SettlementForm from '../../shared/settlement/settlement-form.vue';
import StatusTabs from '../../shared/status-tabs.vue';
import { useExcelExport } from '../../excelExport';
import { optionKey, optionLabel, partyFilter } from '../../supplierLedgerDisplay';
import { useMonthlyLedger } from '../use-monthly-ledger';
import EntryTable from './entry-table.vue';
import ReceiptDialog from './receipt-dialog.vue';
import SummaryTable from './summary-table.vue';

/** 供应商月度往来：先看各单位汇总，点单位看当月逐笔；付款、抵账、收票、调账都从这里登记 */
const route = useRoute();
const ledger = useMonthlyLedger();
const {
  has,
  canView,
  appliedMonth,
  appliedParty,
  partyType,
  withBalance,
  detailId,
  page,
  pageSize,
  draftMonth,
  draftSupplier,
  options,
  optionsError,
  optionsLoading,
  partyCanSettle,
  summary,
  detail,
  error,
  loading,
  filtered,
  reload
} = ledger;

const partyTypes = { '': '全部', SUPPLIER: '材料商', FACTORY: '加工厂' };
const canAddAdjustment = computed(() => has('finance.add_purchasepayable'));
const canRegister = computed(() => has('finance.add_supplierpayment'));
const canOffset = computed(() => has('finance.add_supplieroffset'));
const canViewOutsource = computed(() => has('finance.view_outsourcepayable'));

const directoryLink = computed(() => ({
  text: route.query.a_code ? '返回原表明细' : '历史旧账备查（2026.12前）',
  to: {
    name: 'finance-supplier-ledger',
    query: {
      view: 'directory',
      ...Object.fromEntries(Object.entries(route.query).filter(([key]) => key.startsWith('a_')))
    }
  }
}));

const adjustmentOpen = ref(false);
const invoiceOpen = ref(false);
const inboundId = ref('');
const settlementDraft = shallowRef<SupplierSettlementDraft>();
const settlementDocument = shallowRef<{ kind: SupplierSettlementKind; id: string }>();

const { exporting, exportExcel } = useExcelExport();
/** 导出整月对账单，不受当前页码影响 */
function exportStatement() {
  if (!detail.value || !detailId.value) return;
  const month = appliedMonth.value;
  const party = partyFilter(detailId.value);
  exportExcel(
    () => downloadSupplierLedgerStatement({ month, ...party }),
    `往来对账单-${detail.value.meta.supplier_name}-${month}.xlsx`
  );
}

function openSettlement(row: SupplierLedgerEntry) {
  if (!row.document_id) return;
  settlementDocument.value = {
    kind: row.entry_kind === 'PAYMENT' ? 'payments' : 'offsets',
    id: row.document_id
  };
}

function reopenSettlement(kind: SupplierSettlementKind, id: string) {
  settlementDocument.value = { kind, id };
}

function replaceSettlement(draft: SupplierSettlementDraft) {
  settlementDocument.value = undefined;
  settlementDraft.value = draft;
}

function settlementSaved() {
  settlementDraft.value = undefined;
  reload();
  ledger.reloadOptions();
}

watch([appliedMonth, detailId], () => {
  inboundId.value = '';
});
</script>

<template>
  <NoAccess v-if="!canView" message="无权查看供应商往来明细。" />
  <ListPage v-else title="供应商往来明细">
    <template #actions>
      <RouterLink :to="directoryLink.to" class="directory-link">{{ directoryLink.text }}</RouterLink>
      <template v-if="!detailId">
        <template v-if="canAddAdjustment">
          <ElButton @click="invoiceOpen = true">收票登记</ElButton>
          <ElButton @click="adjustmentOpen = true">记调账/扣款</ElButton>
        </template>
        <template v-if="partyCanSettle">
          <ElButton
            v-if="canOffset"
            :type="canRegister ? undefined : 'primary'"
            @click="settlementDraft = { kind: 'offsets' }"
          >
            抵账
          </ElButton>
          <ElButton v-if="canRegister" type="primary" @click="settlementDraft = { kind: 'payments' }">
            登记付款
          </ElButton>
        </template>
      </template>
    </template>
    <template #notice>
      <ListNotice
        v-if="!detailId"
        :message="optionsError ? '供应商选项加载失败。' : ''"
        @retry="ledger.reloadOptions"
      />
    </template>
    <template #filters>
      <div v-if="detailId" class="flex-y-center gap-16px px-20px py-16px">
        <time :datetime="appliedMonth">{{ appliedMonth.replace('-', '年') }}月</time>
        <strong class="truncate font-600">{{ detail?.meta.supplier_name }}</strong>
        <div class="ml-auto flex gap-12px">
          <ElButton :icon="ArrowLeft" @click="ledger.showSummary">返回列表</ElButton>
          <ElButton v-if="detail" :icon="Download" :loading="exporting" @click="exportStatement">导出 Excel</ElButton>
        </div>
      </div>
      <ListFilters v-else label="往来明细筛选" @search="ledger.applyFilters" @reset="ledger.reset">
        <ElDatePicker
          v-model="draftMonth"
          class="!w-144px"
          type="month"
          value-format="YYYY-MM"
          format="YYYY年MM月"
          :clearable="false"
          aria-label="月份"
        />
        <ElSelect
          v-model="draftSupplier"
          class="!w-224px"
          clearable
          filterable
          :loading="optionsLoading"
          placeholder="往来单位：全部"
          aria-label="供应商"
          no-data-text="暂无往来记录"
        >
          <ElOption
            v-for="item in options"
            :key="optionKey(item)"
            :value="optionKey(item)"
            :label="optionLabel(item)"
          />
        </ElSelect>
      </ListFilters>
    </template>

    <EntryTable
      v-if="detailId"
      :result="detail"
      :factory="detailId.startsWith('factory:')"
      :can-view-outsource="canViewOutsource"
      :page="page"
      :page-size="pageSize"
      :loading="loading"
      :error="error"
      @retry="reload"
      @update:page="ledger.changePage"
      @update:page-size="ledger.changePageSize"
      @open-settlement="openSettlement"
      @open-inbound="inboundId = $event"
    />
    <template v-else>
      <div class="flex shrink-0 flex-wrap items-start">
        <StatusTabs v-model="partyType" :items="partyTypes" label="往来单位类型" />
        <ElCheckbox v-model="withBalance" class="!h-30px">只看有欠款/预付</ElCheckbox>
      </div>
      <SummaryTable
        :result="summary"
        :page="page"
        :page-size="pageSize"
        :loading="loading"
        :error="error"
        :filtered="filtered"
        @retry="reload"
        @update:page="ledger.changePage"
        @update:page-size="ledger.changePageSize"
        @open="ledger.showDetail"
        @clear-filters="ledger.clearFilters"
      />
    </template>
  </ListPage>

  <ReceiptDialog v-if="inboundId" :key="inboundId" :inbound-id="inboundId" @close="inboundId = ''" />
  <SettlementForm
    v-if="settlementDraft"
    :draft="settlementDraft"
    :initial-party="appliedParty"
    @close="settlementDraft = undefined"
    @saved="settlementSaved"
  />
  <SettlementDetail
    v-if="settlementDocument"
    :kind="settlementDocument.kind"
    :document-id="settlementDocument.id"
    @close="settlementDocument = undefined"
    @changed="reload"
    @replace="replaceSettlement"
    @reopen="reopenSettlement"
  />
  <AdjustmentDialog v-if="adjustmentOpen" v-model="adjustmentOpen" @saved="reload" />
  <InvoiceDialog v-if="invoiceOpen" v-model="invoiceOpen" @saved="reload" />
</template>

<style scoped>
.directory-link {
  align-self: center;
  color: var(--erp-color-selected-text);
}
</style>
