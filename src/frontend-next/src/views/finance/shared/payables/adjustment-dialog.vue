<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue';
import { ElMessage } from 'element-plus';
import type { SelectInstance } from 'element-plus';
import { createPayableAdjustment } from '@/api/financeOpeningAdjustments';
import { useGuidedFields } from '@/hooks/use-guided-start';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { adjustmentReasonLabels } from '@/types/financeOpeningAdjustments';
import type { AdjustmentReasonKind } from '@/types/financeOpeningAdjustments';
import { ledgerToday } from '../../supplierLedgerDisplay';
import { loadMessage } from '../request-error';
import { centText } from '../signed-amount';
import { usePartyOptions } from './use-party-options';

type PartyType = 'SUPPLIER' | 'FACTORY';

/** 登记月结调账、扣款：扣款填负数，补差填正数。每次打开重新创建 */
const props = defineProps<{ partyType?: PartyType }>();
const emit = defineEmits<{ saved: [] }>();
const visible = defineModel<boolean>({ required: true });

const { options, loadingOptions, optionsError, loadOptions } = usePartyOptions();
const partySelect = ref<SelectInstance>();
const saving = ref(false);
const error = ref('');
const form = reactive({
  partyType: props.partyType ?? 'SUPPLIER',
  partyId: '',
  businessDate: ledgerToday(),
  reasonKind: 'DEDUCTION' as AdjustmentReasonKind,
  amount: '',
  reason: ''
});
const partyList = computed(() => (form.partyType === 'FACTORY' ? options.value.factories : options.value.suppliers));
useUnsavedChanges(() => form);
useGuidedFields(
  [{ select: () => partySelect.value, filled: () => Boolean(form.partyId) }],
  () => partyList.value.length > 0
);
onMounted(loadOptions);

function issue(amount: string) {
  if (!form.partyId) return '请选择往来单位。';
  if (!/[1-9]/.test(amount)) return '请输入非零调账金额（扣款填负数，补差填正数）。';
  return form.reason.trim() ? '' : '请填写调账或扣款原因。';
}

async function submit() {
  if (saving.value) return;
  const amount = centText(form.amount);
  error.value = issue(amount);
  if (error.value) return;
  saving.value = true;
  try {
    await createPayableAdjustment({
      supplier_id: form.partyType === 'SUPPLIER' ? form.partyId : null,
      factory_id: form.partyType === 'FACTORY' ? form.partyId : null,
      business_date: form.businessDate,
      amount,
      reason_kind: form.reasonKind,
      reason: form.reason.trim()
    });
    ElMessage.success('调账单已登记并计入往来余额。');
    visible.value = false;
    emit('saved');
  } catch (cause) {
    error.value = loadMessage(cause, '调账登记失败。');
  } finally {
    saving.value = false;
  }
}
</script>

<template>
  <AppWindowDialog
    v-model="visible"
    title="登记月结调账 / 扣款"
    :width="720"
    :min-width="280"
    :minimizable="false"
    :close-on-click-modal="false"
    destroy-on-close
  >
    <ElForm label-position="top" class="form-grid" :disabled="saving" @submit.prevent="submit">
      <ElAlert v-if="error" class="is-wide" :title="error" type="error" :closable="false" show-icon />
      <ElFormItem v-if="!partyType" label="单位类型" class="is-wide">
        <ElRadioGroup v-model="form.partyType" @change="form.partyId = ''">
          <ElRadioButton value="SUPPLIER">材料供应商</ElRadioButton>
          <ElRadioButton value="FACTORY">外发加工厂</ElRadioButton>
        </ElRadioGroup>
      </ElFormItem>
      <ElFormItem label="往来单位" required :error="optionsError">
        <ElSelect
          ref="partySelect"
          v-model="form.partyId"
          aria-label="往来单位"
          filterable
          :loading="loadingOptions"
          placeholder="输入关键词搜索"
        >
          <ElOption v-for="item in partyList" :key="item.id" :label="item.name" :value="item.id" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="调账类型" required>
        <ElSelect v-model="form.reasonKind" aria-label="调账类型">
          <ElOption v-for="(label, key) in adjustmentReasonLabels" :key="key" :label="label" :value="key" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem label="业务日期" required>
        <ElDatePicker v-model="form.businessDate" type="date" value-format="YYYY-MM-DD" :clearable="false" />
      </ElFormItem>
      <ElFormItem label="金额（元）" required>
        <ElInput v-model="form.amount" aria-label="金额（元）" inputmode="decimal" placeholder="扣款填负数，如 -100" />
      </ElFormItem>
      <ElFormItem label="调账原因" required class="is-wide">
        <ElInput
          v-model="form.reason"
          aria-label="调账原因"
          type="textarea"
          :rows="3"
          maxlength="500"
          show-word-limit
          placeholder="说明扣款或补差依据"
        />
      </ElFormItem>
    </ElForm>
    <template #footer>
      <ElButton :disabled="saving" @click="visible = false">取消</ElButton>
      <ElButton type="primary" :loading="saving" @click="submit">确认登记</ElButton>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.form-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
  gap: 0 16px;

  .is-wide {
    grid-column: 1 / -1;
  }

  > .el-alert {
    margin-bottom: 12px;
  }

  :deep(.el-date-editor) {
    width: 100%;
  }
}
</style>
