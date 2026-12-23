<script setup lang="ts">
import { computed } from 'vue';
import { formatOutsourcingMoney } from '@/utils/outsourcingPrices';
import FormActions from '@/components/page/form-actions.vue';
import { useTubeOrderFormContext } from '../form-context';

/** 底部固定栏：本单合计、整单备注和保存 */
const {
  entry,
  context,
  combined,
  pending,
  saving,
  locked,
  canCreate,
  storageError,
  piecePickerVisible,
  feesDeferred,
  totalText,
  totalArea,
  plannedAmount,
  remark,
  clearRows,
  submit,
  back
} = useTubeOrderFormContext();

const totalLabel = computed(() =>
  entry.sewingEntry && (combined.value || context.value?.sewing_inputs) ? '本单车缝计划' : '本单计划外发'
);
const submitDisabled = computed(
  () => piecePickerVisible.value || storageError.value || (!pending.value && (locked.value || !canCreate.value))
);
</script>

<template>
  <FormActions
    class="plan-footer flex-none border-1 rounded-8px"
    :submit-text="pending ? '核对本次提交' : entry.submitText"
    :submitting="saving"
    :disabled="submitDisabled"
    @cancel="back"
    @submit="submit"
  >
    <div class="mr-auto min-w-0">
      <p class="flex flex-wrap items-baseline gap-x-16px">
        <span>
          {{ totalLabel }}
          <strong class="plan-total">{{ totalText }}</strong>
        </span>
        <span v-if="!entry.cutting">
          喷塑总面积
          <strong class="plan-total">{{ formatOutsourcingMoney(totalArea, '—') }}</strong>
          ㎡
        </span>
        <span v-if="feesDeferred" class="planned-amount">加工费暂缓</span>
        <span v-else class="planned-amount">
          计划加工金额
          <strong class="plan-total">{{ formatOutsourcingMoney(plannedAmount) }}</strong>
          元
        </span>
      </p>
      <p v-if="!entry.printEntry" class="text-12px text-secondary">
        计划默认取BOM数量，可手填；进度仍按BOM计算。保存总单不预留库存，实际发出时才交接或扣库。
      </p>
    </div>
    <ElInput
      v-model="remark"
      class="max-w-320px flex-1"
      aria-label="外发备注"
      :disabled="locked || !canCreate"
      type="textarea"
      :rows="2"
      :maxlength="2000"
      resize="none"
      placeholder="外发备注（选填）"
    />
    <ElButton :disabled="locked" @click="clearRows">重填</ElButton>
  </FormActions>
</template>

<style scoped>
.plan-total {
  color: var(--erp-color-brand);
  font-size: 16px;
  font-weight: 600;
}
</style>
