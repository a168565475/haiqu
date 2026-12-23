<script setup lang="ts">
import { computed, shallowRef } from 'vue';
import { Plus } from '@element-plus/icons-vue';
import UnderlineTabs from '@/components/common/UnderlineTabs.vue';
import ListFilters from '@/components/list/list-filters.vue';
import ListPage from '@/components/list/list-page.vue';
import { useAuthStore } from '@/stores/auth';
import type { SupplierSettlementDraft } from '@/types/financeSupplierLedger';
import type { SupplierPaymentApplicationContext } from '@/types/financeSupplierPayments';
import ListNotice from '../shared/list-notice.vue';
import NoAccess from '../shared/no-access.vue';
import SettlementDetail from '../shared/settlement/settlement-detail.vue';
import SettlementForm from '../shared/settlement/settlement-form.vue';
import { optionKey, optionLabel, partyKey } from '../supplierLedgerDisplay';
import ApplicationDetail from './modules/application-detail.vue';
import ApplicationForm from './modules/application-form.vue';
import ApplicationTable from './modules/application-table.vue';
import DueDetails from './modules/due-details.vue';
import DueTable from './modules/due-table.vue';
import PaymentTable from './modules/payment-table.vue';
import { usePaymentLists } from './use-payment-lists';
import type { PaymentTab, PaymentTableState } from './use-payment-lists';

type PaymentDialog =
  | { kind: 'new'; supplierId?: string; dueThroughMonth?: string }
  | { kind: 'application' | 'payment'; id: string }
  | { kind: 'register'; draft: SupplierSettlementDraft; application?: SupplierPaymentApplicationContext };

const tabs: Record<PaymentTab, string> = { applications: '付款申请', payments: '付款记录', due: '到期货款' };
const dateLabels: Record<PaymentTab, string> = {
  applications: '申请月份',
  payments: '付款月份',
  due: '目标月份'
};

const auth = useAuthStore();
const allowed = (permission: string) =>
  auth.identityReady && (auth.user?.is_superuser === true || auth.hasPermission(permission));
const canView = computed(() => allowed('finance.view_supplierpayment'));
const canApply = computed(() => allowed('finance.add_supplierpaymentapplication'));
const canRegister = computed(() => allowed('finance.add_supplierpayment'));

const lists = usePaymentLists(canView);
const {
  tab,
  filters,
  applied,
  paging,
  total,
  applications,
  payments,
  duePayables,
  suppliers,
  rowsLoading,
  supplierLoading,
  rowsError,
  supplierError,
  reloadRows,
  dueDetailId,
  dueDetailPage,
  dueDetailSize
} = lists;
const activeTab = computed({ get: () => tab.value, set: lists.selectTab });
const filtered = computed(() => Boolean(applied.value.supplierId));

const tableState = computed((): PaymentTableState => ({
  total: total.value,
  page: paging.value.page,
  pageSize: paging.value.size,
  loading: rowsLoading.value,
  error: rowsError.value,
  errorTitle: '付款列表加载失败',
  onRetry: reloadRows,
  'onUpdate:page': lists.changePage,
  'onUpdate:pageSize': lists.changePageSize
}));

const dueDetailName = computed(
  () =>
    suppliers.value.find(item => optionKey(item) === dueDetailId.value)?.supplier_name ??
    duePayables.value.find(item => partyKey(item) === dueDetailId.value)?.supplier_name
);
const canOpenDuePayable = computed(() =>
  allowed(dueDetailId.value?.startsWith('factory:') ? 'finance.view_outsourcepayable' : 'finance.view_purchasepayable')
);
const showDueDetail = (party?: string) =>
  lists.updateDueQuery({ detail: party, detail_page: undefined, detail_size: undefined });

const dialog = shallowRef<PaymentDialog>();
function openDueApplication(supplierId: string) {
  dialog.value = { kind: 'new', supplierId, dueThroughMonth: applied.value.month };
}
function openApplication(id: string) {
  dialog.value = { kind: 'application', id };
}
function openPayment(id: string) {
  dialog.value = { kind: 'payment', id };
}
function register(application?: SupplierPaymentApplicationContext) {
  dialog.value = { kind: 'register', draft: { kind: 'payments' }, application };
}
/** 从申请进来登记的，关掉后回到那张申请 */
function closeRegistration() {
  const current = dialog.value;
  if (current?.kind === 'register' && current.application) openApplication(current.application.id);
  else dialog.value = undefined;
}
function onApplicationSaved(id: string) {
  reloadRows();
  openApplication(id);
}
function onPaymentSaved() {
  reloadRows();
  closeRegistration();
}
</script>

<template>
  <NoAccess v-if="!canView" message="无权查看供应商付款。" />
  <ListPage v-else title="供应商付款">
    <template #actions>
      <ElButton v-if="tab === 'applications' && canApply" type="primary" :icon="Plus" @click="dialog = { kind: 'new' }">
        新建申请
      </ElButton>
      <ElButton v-if="tab === 'payments' && canRegister" type="primary" :icon="Plus" @click="register()">
        登记付款
      </ElButton>
    </template>
    <template #notice><ListNotice :message="supplierError" @retry="lists.reloadSuppliers" /></template>
    <template #filters>
      <UnderlineTabs v-model="activeTab" class="px-20px pt-12px" :items="tabs" label="付款页签" />
      <ListFilters label="供应商付款筛选" @search="lists.applyFilters" @reset="lists.reset">
        <label class="flex-y-center gap-8px">
          <span class="text-secondary">{{ dateLabels[tab] }}</span>
          <ElDatePicker
            v-model="filters.draft.month"
            class="!w-144px"
            type="month"
            value-format="YYYY-MM"
            format="YYYY年MM月"
            :clearable="false"
            :aria-label="dateLabels[tab]"
          />
        </label>
        <ElSelect
          v-model="filters.draft.supplierId"
          class="!w-224px"
          placeholder="往来单位：全部"
          aria-label="筛选供应商"
          clearable
          filterable
          :loading="supplierLoading"
        >
          <ElOption
            v-for="item in suppliers"
            :key="optionKey(item)"
            :label="optionLabel(item)"
            :value="optionKey(item)"
          />
        </ElSelect>
      </ListFilters>
    </template>

    <ApplicationTable
      v-if="tab === 'applications'"
      :state="tableState"
      :filtered="filtered"
      :rows="applications"
      @clear-filters="lists.clearSupplier"
      @open="openApplication"
    />
    <PaymentTable
      v-else-if="tab === 'payments'"
      :state="tableState"
      :filtered="filtered"
      :rows="payments"
      @clear-filters="lists.clearSupplier"
      @open="openPayment"
    />
    <DueTable
      v-else
      :state="tableState"
      :filtered="filtered"
      :rows="duePayables"
      :can-apply="canApply"
      @clear-filters="lists.clearSupplier"
      @open="showDueDetail"
      @apply="openDueApplication"
    />
  </ListPage>

  <DueDetails
    v-if="canView && dueDetailId"
    :party="dueDetailId"
    :supplier-name="dueDetailName"
    :month="applied.month"
    :page="dueDetailPage"
    :page-size="dueDetailSize"
    :can-open-payable="canOpenDuePayable"
    @page="lists.updateDueQuery({ detail_page: $event })"
    @page-size="lists.updateDueQuery({ detail_size: $event, detail_page: undefined })"
    @close="showDueDetail()"
  />
  <ApplicationForm
    v-if="dialog?.kind === 'new'"
    :initial-supplier="dialog.supplierId ?? applied.supplierId"
    :due-through-month="dialog.dueThroughMonth"
    :suppliers="suppliers"
    :loading-suppliers="supplierLoading"
    @close="dialog = undefined"
    @saved="onApplicationSaved"
  />
  <ApplicationDetail
    v-if="dialog?.kind === 'application'"
    :application-id="dialog.id"
    @close="dialog = undefined"
    @register="register"
    @payment="openPayment"
    @changed="reloadRows"
  />
  <SettlementForm
    v-if="dialog?.kind === 'register'"
    :draft="dialog.draft"
    :application="dialog.application"
    :initial-party="applied.supplierId"
    standalone
    @close="closeRegistration"
    @saved="onPaymentSaved"
  />
  <SettlementDetail
    v-if="dialog?.kind === 'payment'"
    kind="payments"
    :document-id="dialog.id"
    standalone
    @close="dialog = undefined"
    @changed="reloadRows"
    @reopen="(_, id) => openPayment(id)"
    @application="openApplication"
    @replace="draft => (dialog = { kind: 'register', draft })"
  />
</template>
