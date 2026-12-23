<script setup lang="ts">
import { computed, ref, shallowRef, watch } from 'vue';
import { fetchSupplierDuePayableDetails } from '@/api/financeSupplierPayments';
import { PAGE_SIZES } from '@/hooks/use-list-page';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import CellLink from '@/components/list/cell-link.vue';
import type { SupplierDuePayable, SupplierPaymentPage } from '@/types/financeSupplierPayments';
import { httpStatus, loadMessage } from '../../shared/request-error';
import { ledgerMoney, partyFilter, payableRoute } from '../../supplierLedgerDisplay';

/** 一家单位到期货款的逐张应付 */
const props = defineProps<{
  party: string;
  supplierName?: string;
  month: string;
  page: number;
  pageSize: number;
  canOpenPayable: boolean;
}>();
const emit = defineEmits<{ close: []; page: [value: number]; pageSize: [value: number] }>();

const result = shallowRef<SupplierPaymentPage<SupplierDuePayable>>();
const loading = ref(false);
const error = ref('');
const reloads = ref(0);
const isFactory = computed(() => props.party.startsWith('factory:'));

watch(
  () => [props.party, props.month, props.page, props.pageSize, reloads.value],
  async (_, __, cleanup) => {
    const controller = new AbortController();
    cleanup(() => controller.abort());
    error.value = '';
    loading.value = true;
    try {
      const response = await fetchSupplierDuePayableDetails(
        { month: props.month, ...partyFilter(props.party), page: props.page, page_size: props.pageSize },
        controller.signal
      );
      if (!controller.signal.aborted) result.value = response;
    } catch (cause) {
      if (controller.signal.aborted) return;
      if (props.page > 1 && httpStatus(cause) === 404) emit('page', props.page - 1);
      else error.value = loadMessage(cause, '到期货款明细加载失败。');
    } finally {
      if (!controller.signal.aborted) loading.value = false;
    }
  },
  { immediate: true }
);
</script>

<template>
  <AppWindowDialog
    model-value
    :title="supplierName ? `到期货款明细 · ${supplierName}` : '到期货款明细'"
    :width="1100"
    :min-width="340"
    :minimizable="false"
    @update:model-value="!$event && emit('close')"
  >
    <section class="flex-col gap-12px" aria-label="到期货款明细">
      <ElAlert v-if="error" type="error" :title="error" :closable="false">
        <ElButton link type="primary" @click="reloads += 1">重试</ElButton>
      </ElAlert>
      <ElTable
        v-else
        v-loading="loading"
        :data="result?.data ?? []"
        row-key="id"
        :max-height="420"
        empty-text="暂无到期可申请货款"
      >
        <ElTableColumn label="应付单号" min-width="164">
          <template #default="{ row }">
            <CellLink
              v-if="canOpenPayable"
              :to="payableRoute(row.payable_kind, row.id, isFactory)"
              :text="row.number"
            />
            <span v-else>{{ row.number }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn prop="inbound_date" :label="isFactory ? '业务日期' : '收货日期'" width="112" />
        <ElTableColumn prop="receipt_month" label="货款月份" width="100" />
        <ElTableColumn label="账期月数" width="96">
          <template #default="{ row }">{{ row.payment_term_months }} 个月</template>
        </ElTableColumn>
        <ElTableColumn prop="due_month" label="到期月份" width="100" />
        <ElTableColumn label="当前未抵金额" min-width="130" align="right">
          <template #default="{ row }">{{ ledgerMoney(row.current_balance) }}</template>
        </ElTableColumn>
        <ElTableColumn label="申请占用金额" min-width="130" align="right">
          <template #default="{ row }">{{ ledgerMoney(row.occupied_amount) }}</template>
        </ElTableColumn>
        <ElTableColumn label="可申请金额" min-width="122" align="right">
          <template #default="{ row }">{{ ledgerMoney(row.requestable_amount) }}</template>
        </ElTableColumn>
      </ElTable>
      <footer v-if="!error && result" class="flex-y-center justify-between">
        <span class="text-secondary">共 {{ result.meta.total }} 条</span>
        <ElPagination
          :current-page="page"
          :page-size="pageSize"
          :total="result.meta.total"
          :page-sizes="PAGE_SIZES"
          :pager-count="5"
          layout="sizes, prev, pager, next"
          @update:current-page="emit('page', $event)"
          @update:page-size="emit('pageSize', $event)"
        />
      </footer>
    </section>
  </AppWindowDialog>
</template>
