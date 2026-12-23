<script setup lang="ts">
import { computed, ref } from 'vue';
import type { SelectInstance } from 'element-plus';
import { useGuidedFields } from '@/hooks/use-guided-start';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import { moneyFromCents, optionKey, optionLabel } from '../../supplierLedgerDisplay';
import { useApplicationForm } from '../use-application-form';
import type { ApplicationFormProps } from '../use-application-form';
import PayableMonths from './payable-months.vue';

/** 新建付款申请：选单位、按月选款、填金额，一个窗口办完 */
const props = defineProps<ApplicationFormProps>();
const emit = defineEmits<{ close: []; saved: [id: string] }>();

const state = useApplicationForm(props, id => emit('saved', id));
const {
  busy,
  uncertain,
  refreshRequired,
  error,
  save,
  supplier,
  date,
  payee,
  note,
  months,
  showAll,
  amounts,
  loading,
  total,
  reload
} = state;

const supplierSelect = ref<SelectInstance>();
useGuidedFields(
  [{ select: () => supplierSelect.value, filled: () => Boolean(supplier.value) }],
  () => props.suppliers.length > 0
);
useUnsavedChanges(() => [supplier.value, payee.value, note.value, amounts.value]);

const locked = computed(() => busy.value || uncertain.value);
const ranges = computed(() => [
  { all: false, label: `截至 ${props.dueThroughMonth} 到期` },
  { all: true, label: '全部可选欠款' }
]);

function close() {
  if (!locked.value) emit('close');
}
</script>

<template>
  <AppWindowDialog
    model-value
    title="新建付款申请"
    :width="1160"
    :min-width="360"
    :auto-max-height-ratio="0.94"
    :minimizable="false"
    :close-on-click-modal="false"
    :close-on-press-escape="!locked"
    :show-close="!locked"
    @update:model-value="close"
  >
    <ElForm
      id="supplier-payment-application"
      class="flex-col gap-12px"
      label-position="top"
      :disabled="locked"
      @submit.prevent="save"
    >
      <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon>
        <ElButton v-if="refreshRequired" link type="primary" @click="reload">刷新可申请额</ElButton>
      </ElAlert>
      <div class="application-fields">
        <ElFormItem label="往来单位" required>
          <ElSelect
            ref="supplierSelect"
            v-model="supplier"
            filterable
            placeholder="选择供应商或加工厂"
            aria-label="申请供应商"
            :loading="loadingSuppliers"
          >
            <ElOption
              v-for="item in suppliers"
              :key="optionKey(item)"
              :label="optionLabel(item)"
              :value="optionKey(item)"
            />
          </ElSelect>
        </ElFormItem>
        <ElFormItem label="申请日期" required>
          <ElDatePicker v-model="date" value-format="YYYY-MM-DD" aria-label="申请日期" />
        </ElFormItem>
        <ElFormItem label="收款抬头" required>
          <ElInput v-model="payee" maxlength="255" aria-label="收款抬头" />
        </ElFormItem>
        <ElFormItem label="付款说明">
          <ElInput v-model="note" maxlength="500" aria-label="付款说明" placeholder="选填" />
        </ElFormItem>
      </div>
      <section
        v-if="supplier && (loading || months.length || !error)"
        v-loading="loading"
        class="flex-col gap-12px"
        aria-label="按货款月选款"
      >
        <ElRadioGroup v-if="dueThroughMonth" v-model="showAll" aria-label="选款范围">
          <ElRadioButton v-for="range in ranges" :key="range.label" :value="range.all">
            {{ range.label }}
          </ElRadioButton>
        </ElRadioGroup>
        <PayableMonths :state="state" />
      </section>
    </ElForm>
    <template #footer>
      <div class="w-full flex-y-center gap-8px">
        <span class="ml-auto mr-12px flex items-baseline gap-8px">
          <span class="text-secondary">申请合计（元）</span>
          <strong class="text-16px font-600 tabular-nums">{{ moneyFromCents(total) }}</strong>
        </span>
        <ElButton :disabled="locked" @click="close">取消</ElButton>
        <ElButton
          type="primary"
          native-type="submit"
          form="supplier-payment-application"
          :loading="busy"
          :disabled="loading || loadingSuppliers || refreshRequired"
        >
          {{ uncertain ? '重试原申请' : '提交申请' }}
        </ElButton>
      </div>
    </template>
  </AppWindowDialog>
</template>

<style scoped lang="scss">
.application-fields {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 0 16px;

  :deep(.el-form-item) {
    margin-bottom: 0;
  }

  :deep(.el-date-editor) {
    width: 100%;
  }

  @media (width <= 900px) {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    row-gap: 12px;
  }
}
</style>
