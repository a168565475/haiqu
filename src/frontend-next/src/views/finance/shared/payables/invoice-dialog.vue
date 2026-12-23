<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import type { SelectInstance } from 'element-plus';
import { createSupplierInvoice, listSupplierInvoices, voidSupplierInvoice } from '@/api/financeSupplierInvoices';
import { useGuidedFields } from '@/hooks/use-guided-start';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { useAuthStore } from '@/stores/auth';
import type { SupplierInvoice, SupplierInvoiceRecordKind } from '@/types/financeSupplierInvoices';
import { ledgerMoney, ledgerToday } from '../../supplierLedgerDisplay';
import { loadMessage } from '../request-error';
import { centText } from '../signed-amount';
import { usePanelList } from '../use-panel-list';
import { askVoidReason } from './ask-void-reason';
import { usePartyOptions } from './use-party-options';

/** 供应商收票登记：上面填一张票，下面列出该单位已登记的票，录错可作废。每次打开重新创建 */
const emit = defineEmits<{ saved: [] }>();
const visible = defineModel<boolean>({ required: true });

const auth = useAuthStore();
const canVoid = computed(
  () => auth.user?.is_superuser === true || auth.hasPermission('finance.confirm_purchasepayable')
);
const { options, loadingOptions, optionsError, loadOptions } = usePartyOptions();
const partySelect = ref<SelectInstance>();
const saving = ref(false);
const error = ref('');
const form = reactive({
  partyType: 'SUPPLIER' as 'SUPPLIER' | 'FACTORY',
  partyId: '',
  recordKind: 'INVOICE' as SupplierInvoiceRecordKind,
  invoiceDate: ledgerToday(),
  invoiceNumber: '',
  amount: '',
  taxRate: '',
  note: ''
});
const partyList = computed(() => (form.partyType === 'FACTORY' ? options.value.factories : options.value.suppliers));
useUnsavedChanges(() => form);
useGuidedFields(
  [{ select: () => partySelect.value, filled: () => Boolean(form.partyId) }],
  () => partyList.value.length > 0
);
onMounted(loadOptions);

const {
  rows: invoices,
  total: invoiceTotal,
  page: invoicePage,
  pageSize: invoicePageSize,
  error: invoiceError,
  reload,
  changePage
} = usePanelList<SupplierInvoice>({
  watch: () => form.partyId,
  fetch: (page, signal) => {
    const party = form.partyType === 'FACTORY' ? { factory_id: form.partyId } : { supplier_id: form.partyId };
    return listSupplierInvoices({ page, ...party }, signal);
  },
  errorText: '已登记发票加载失败。',
  enabled: () => Boolean(form.partyId)
});

async function voidInvoice(row: SupplierInvoice) {
  const reason = await askVoidReason(`作废收票记录 ${row.number}`);
  if (!reason) return;
  try {
    await voidSupplierInvoice(row.id, reason, row.etag);
    ElMessage.success('收票记录已作废。');
    reload();
    emit('saved');
  } catch (cause) {
    ElMessage.error(loadMessage(cause, '作废失败。'));
  }
}

function issue(amount: string) {
  if (!form.partyId) return '请选择往来单位。';
  return /[1-9]/.test(amount) && !amount.startsWith('-') ? '' : '请输入大于 0 的发票金额。';
}

async function submit() {
  if (saving.value) return;
  const amount = centText(form.amount);
  error.value = issue(amount);
  if (error.value) return;
  saving.value = true;
  try {
    await createSupplierInvoice({
      supplier_id: form.partyType === 'SUPPLIER' ? form.partyId : null,
      factory_id: form.partyType === 'FACTORY' ? form.partyId : null,
      record_kind: form.recordKind,
      invoice_date: form.invoiceDate,
      invoice_number: form.invoiceNumber.trim(),
      amount,
      tax_rate: form.taxRate.trim() || null,
      note: form.note.trim()
    });
    ElMessage.success(form.recordKind === 'INVOICE' ? '收票已登记，欠票余额已更新。' : '期初欠票已登记。');
    emit('saved');
    visible.value = false;
  } catch (cause) {
    error.value = loadMessage(cause, '发票登记失败。');
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    title="供应商收票登记"
    :width="860"
    :min-width="280"
    :minimizable="false"
    :close-on-click-modal="false"
  >
    <div class="flex-col gap-12px">
      <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
      <ElForm label-position="top" class="invoice-form" :disabled="saving" @submit.prevent="submit">
        <ElFormItem label="单位类型">
          <ElRadioGroup v-model="form.partyType" @change="form.partyId = ''">
            <ElRadioButton value="SUPPLIER">材料商</ElRadioButton>
            <ElRadioButton value="FACTORY">加工厂</ElRadioButton>
          </ElRadioGroup>
        </ElFormItem>
        <ElFormItem label="登记类型" class="is-double">
          <ElRadioGroup v-model="form.recordKind">
            <ElRadioButton value="INVOICE">收票登记（减少欠票）</ElRadioButton>
            <ElRadioButton value="OPENING_PENDING">期初欠票</ElRadioButton>
          </ElRadioGroup>
        </ElFormItem>
        <ElFormItem label="往来单位" required class="is-double" :error="optionsError">
          <ElSelect
            ref="partySelect"
            v-model="form.partyId"
            aria-label="往来单位"
            filterable
            :loading="loadingOptions"
            placeholder="输入名称搜索往来单位"
          >
            <ElOption v-for="item in partyList" :key="item.id" :label="item.name" :value="item.id" />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="开票日期" required>
          <ElDatePicker v-model="form.invoiceDate" type="date" value-format="YYYY-MM-DD" />
        </ElFormItem>
        <ElFormItem label="发票号码">
          <ElInput v-model="form.invoiceNumber" aria-label="发票号码" placeholder="选填，可填多张或尾号" />
        </ElFormItem>
        <ElFormItem label="金额（元）" required>
          <ElInput v-model="form.amount" aria-label="金额（元）" inputmode="decimal" placeholder="发票含税金额" />
        </ElFormItem>
        <ElFormItem label="税率（%）">
          <ElInput v-model="form.taxRate" aria-label="税率（%）" inputmode="decimal" placeholder="选填，如 13" />
        </ElFormItem>
        <ElFormItem label="备注" class="is-double">
          <ElInput v-model="form.note" aria-label="备注" maxlength="500" placeholder="选填" />
        </ElFormItem>
      </ElForm>
      <ElAlert v-if="invoiceError" type="error" :closable="false" :title="invoiceError">
        <ElButton link type="primary" @click="reload">重试</ElButton>
      </ElAlert>
      <section v-else-if="form.partyId" class="flex-col gap-8px" aria-label="该单位已登记发票">
        <h3 class="text-14px font-600">该单位已登记发票</h3>
        <ElTable :data="invoices" row-key="id" max-height="220" empty-text="该单位暂无收票记录">
          <ElTableColumn prop="invoice_date" label="开票日期" width="112" />
          <ElTableColumn prop="record_kind_display" label="类型" width="100" show-overflow-tooltip />
          <ElTableColumn prop="invoice_number" label="发票号码" min-width="130" show-overflow-tooltip />
          <ElTableColumn label="金额（元）" width="124" align="right">
            <template #default="{ row }">{{ ledgerMoney(row.amount) }}</template>
          </ElTableColumn>
          <ElTableColumn label="操作" width="90" fixed="right">
            <template #default="{ row }">
              <ElButton
                v-if="canVoid && row.status === 'ACTIVE'"
                size="small"
                type="danger"
                plain
                @click="voidInvoice(row)"
              >
                作废
              </ElButton>
              <span v-else>{{ row.status_display }}</span>
            </template>
          </ElTableColumn>
        </ElTable>
        <ElPagination
          v-if="invoiceTotal > invoicePageSize"
          class="self-end"
          :current-page="invoicePage"
          :page-size="invoicePageSize"
          :total="invoiceTotal"
          layout="prev, pager, next"
          @update:current-page="changePage"
        />
      </section>
    </div>
    <template #footer>
      <ElButton :disabled="saving" @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="submit">确认登记</ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.invoice-form {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 0 16px;

  .is-double {
    grid-column: span 2;
  }

  :deep(.el-date-editor) {
    width: 100%;
  }

  @media (width <= 900px) {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
