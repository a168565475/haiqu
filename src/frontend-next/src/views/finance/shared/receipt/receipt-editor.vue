<script setup lang="ts">
import { computed } from 'vue';
import { useUnsavedChanges } from '@/hooks/use-unsaved-changes';
import AppWindowDialog from '@/components/common/AppWindowDialog.vue';
import type { Receipt, ReceiptType } from '@/types/financeReceipts';
import AmountList from '../amount-list.vue';
import ImagePreview from '../image-preview.vue';
import GoodsReceiptFields from './goods-receipt-fields.vue';
import ReceiptAccountLines from './receipt-account-lines.vue';
import ReceiptSourceFields from './receipt-source-fields.vue';
import ReceiptUploads from './receipt-uploads.vue';
import { useReceiptEditor } from './use-receipt-editor';

/** 登记订金、登记货款窗口，收款确认单和对账单详情共用 */
const props = defineProps<{ modelValue: boolean; receiptType: ReceiptType; initialStatementId?: string }>();
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; saved: [value: Receipt] }>();

const editor = useReceiptEditor(props, {
  close: () => emit('update:modelValue', false),
  saved: receipt => emit('saved', receipt)
});
const {
  task,
  statement,
  latest,
  accountLines,
  accountInputs,
  uploads,
  uploadBusy,
  uploadPending,
  depositAllocations,
  discountAmount,
  pureDeposit,
  goodsValid,
  goodsSummary,
  submitting,
  loading,
  switchingSource,
  uncertain,
  conflict,
  error,
  fieldErrors,
  preview,
  hidePreview,
  cash,
  fees,
  disabled,
  canAdd,
  afterDeposit,
  afterBank,
  chooseTask,
  chooseStatement,
  setPureDeposit,
  close,
  compareLatest,
  acceptLatest,
  save,
  showAttachment,
  confirmLeave,
  pendingContent
} = editor;
useUnsavedChanges(pendingContent);

const isDeposit = computed(() => props.receiptType === 'DEPOSIT');
const uploadLocked = computed(() => submitting.value || uncertain.value || !statement.value);
const depositRows = computed(() => [
  { label: '对账金额', value: statement.value?.amount },
  { label: '当前未付', value: statement.value?.outstanding_amount },
  { label: '本次订金 / 到账', value: cash.value, strong: true },
  { label: '可用订金（登记后）', value: afterDeposit.value, divider: true },
  { label: '累计银行到账（本次后）', value: afterBank.value },
  { label: '手续费（不抵债）', value: fees.value }
]);
const footer = computed(() =>
  isDeposit.value
    ? {
        amountLabel: '订金',
        amount: cash.value || '—',
        afterLabel: '登记后未付',
        after: statement.value?.outstanding_amount || '—'
      }
    : {
        amountLabel: '本次核销',
        amount: goodsSummary.value.settledAmount,
        afterLabel: '核销后未付',
        after: goodsSummary.value.outstandingAfter
      }
);

defineExpose({ confirmLeave });
</script>

<template>
  <AppWindowDialog
    :model-value="modelValue"
    :title="isDeposit ? '登记订金' : '登记货款'"
    :width="1120"
    :auto-max-height-ratio="0.94"
    :min-width="280"
    :minimizable="false"
    :close-on-click-modal="false"
    :before-close="close"
    destroy-on-close
    @update:model-value="emit('update:modelValue', $event)"
  >
    <ElForm label-position="top" class="flex-col gap-12px" :disabled="disabled" @submit.prevent="save">
      <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
      <ElAlert
        v-if="uncertain"
        title="提交结果尚未确认，草稿和原提交标识已保留。请重试原提交，确认结果后再继续。"
        type="warning"
        :closable="false"
      />
      <div v-if="conflict"><ElButton :disabled="disabled" @click="compareLatest">查看最新账单并比较</ElButton></div>
      <section v-if="latest" class="flex-col gap-8px border-1 border-line rounded-8px border-solid p-12px">
        <strong class="font-600">
          最新账单：{{ latest.number }} · {{ latest.status === 'ACTIVE' ? '有效' : '已作废' }}
        </strong>
        <p>
          当前未付 {{ latest.outstanding_amount }} 元 · 可用订金
          {{ latest.available_deposit_amount }} 元；当前输入保留。
        </p>
        <div>
          <ElButton :disabled="latest.status !== 'ACTIVE'" @click="acceptLatest">已比较，使用最新版本继续核对</ElButton>
        </div>
      </section>
      <ReceiptSourceFields
        v-loading="loading"
        :task="task"
        :statement="statement"
        :disabled="disabled"
        :guided="!initialStatementId"
        @task="chooseTask"
        @statement="chooseStatement"
      />

      <div v-if="isDeposit" class="receipt-workspace">
        <div class="min-w-0 flex-col gap-20px">
          <ReceiptAccountLines
            v-model="accountLines"
            deposit
            :field-errors="fieldErrors"
            :disabled="disabled || !statement"
          />
          <ReceiptUploads
            :ref="editor.uploadRef"
            v-model="uploads"
            :statement-id="statement?.id || ''"
            :disabled="uploadLocked"
            @busy="uploadBusy = $event"
            @pending="uploadPending = $event"
          />
        </div>
        <aside class="summary-panel" aria-label="订金登记结果">
          <h3 class="text-14px font-600">订金登记结果</h3>
          <p class="mb-8px text-12px text-secondary">订金先到账，本次不减少未付。</p>
          <AmountList :rows="depositRows" />
          <p class="mt-10px text-12px text-secondary">保存后增加本账单的可用订金，货款核销时填写使用金额。</p>
        </aside>
      </div>
      <GoodsReceiptFields
        v-else
        :key="statement?.id || 'empty'"
        v-model:deposit-allocations="depositAllocations"
        v-model:discount-amount="discountAmount"
        :statement="statement"
        :account-lines="accountInputs"
        :upload-ids="uploads.map(item => item.id)"
        :pure-deposit="pureDeposit"
        :disabled="disabled"
        @update:pure-deposit="setPureDeposit"
        @validity="goodsValid = $event"
        @summary="goodsSummary = $event"
        @preview="showAttachment"
        @refresh="compareLatest"
      >
        <template #accounts>
          <ReceiptAccountLines
            v-if="!pureDeposit"
            v-model="accountLines"
            :field-errors="fieldErrors"
            :disabled="disabled || !statement"
          />
          <p v-else class="text-secondary">仅使用本账单订金，无需新增到账账户行。</p>
        </template>
        <template #uploads>
          <ReceiptUploads
            v-show="!pureDeposit"
            :ref="editor.uploadRef"
            v-model="uploads"
            :statement-id="statement?.id || ''"
            :disabled="uploadLocked"
            @busy="uploadBusy = $event"
            @pending="uploadPending = $event"
          />
          <p v-if="pureDeposit" class="text-secondary">沿用所选订金的原水单，无需新上传。</p>
        </template>
      </GoodsReceiptFields>
    </ElForm>
    <template #footer>
      <div class="w-full flex-y-center gap-8px">
        <span class="mr-auto flex items-baseline gap-8px">
          <span class="text-secondary">{{ footer.amountLabel }}</span>
          <strong class="text-16px font-600 tabular-nums">{{ footer.amount }} 元</strong>
          <span class="ml-12px text-secondary">{{ footer.afterLabel }}</span>
          <strong class="text-16px font-600 tabular-nums">{{ footer.after }} 元</strong>
        </span>
        <ElButton :disabled="disabled" @click="close()">取消</ElButton>
        <ElButton
          type="primary"
          :loading="submitting"
          :disabled="loading || uploadBusy || switchingSource || !canAdd"
          @click="save"
        >
          {{ uncertain ? '重试原提交' : '保存并生效' }}
        </ElButton>
      </div>
    </template>
  </AppWindowDialog>
  <ImagePreview :image="preview" @close="hidePreview" />
</template>

<style scoped lang="scss">
@use './workspace' as *;

.receipt-workspace {
  @include receipt-workspace;
}

.summary-panel {
  @include summary-panel;
}
</style>
