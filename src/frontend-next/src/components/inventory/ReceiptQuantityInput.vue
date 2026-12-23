<script setup lang="ts">
import { inject, ref, useId } from 'vue'
import { activeReceiptTip } from '@/composables/useReceiptSets'

defineOptions({ inheritAttrs: false })
defineProps<{ error: string }>()
const active = inject(activeReceiptTip, ref(''))
const id = useId()
const focused = ref(false)
function hideTip() {
  if (active.value === id && !focused.value) active.value = ''
}
</script>

<template>
  <ElTooltip :visible="!!error && active === id" placement="top-start" effect="light"
    :show-after="0" :hide-after="0" :enterable="false" :trigger-keys="[]" popper-class="receipt-quantity-tip">
    <template #content><span v-if="error" role="alert">{{ error }}</span></template>
    <ElInput v-bind="$attrs" :aria-invalid="!!error" :aria-description="error || undefined"
      @mouseenter="active = id" @mouseleave="hideTip" @input="active = id"
      @focus="focused = true; active = id" @blur="focused = false; hideTip()">
      <template v-if="$slots.suffix" #suffix><slot name="suffix" /></template>
    </ElInput>
  </ElTooltip>
</template>

<style lang="scss">
.receipt-quantity-tip.el-popper.is-light {
  padding: 6px 10px;
  color: var(--erp-color-danger);
  background: var(--erp-color-danger-soft);
  border-color: var(--erp-color-danger-border);
  .el-popper__arrow::before { background: var(--erp-color-danger-soft); border-color: var(--erp-color-danger-border); }
}
</style>
