<script setup lang="ts">
import {
  formatQuantityInput,
  isMeterPipeLine,
  isWeightLine,
  isWeightPipeLine,
  pipePurchaseMeters,
  setPipePurchaseMeters
} from '../order-line';
import type { OrderLine } from '../order-line';

/** 实际采购数量：管材按米、管材和五金按重量，其他按来源单位。直接改表格里的这一行 */
const props = defineProps<{
  sample: boolean;
  /** 离开输入框时不四舍五入：填 0 表示不买，很小的数量不能变成 0 */
  keepInput: boolean;
}>();
const line = defineModel<OrderLine>({ required: true });

function roundInput(precision: number) {
  if (props.keepInput) return;
  line.value.actual_purchase_quantity = formatQuantityInput(line.value.actual_purchase_quantity, precision);
}
</script>

<template>
  <ElInput
    v-if="isMeterPipeLine(line)"
    :model-value="pipePurchaseMeters(line)"
    inputmode="decimal"
    maxlength="19"
    aria-label="实际采购数量（米）"
    @update:model-value="setPipePurchaseMeters(line, $event)"
  >
    <template #append>米</template>
  </ElInput>
  <template v-else-if="isWeightLine(line)">
    <ElInput
      v-model="line.actual_purchase_quantity"
      :aria-label="`第 ${line.line_number} 行实际采购重量（kg）`"
      inputmode="decimal"
      placeholder="请输入数量"
      @blur="roundInput(4)"
    >
      <template #append>kg</template>
    </ElInput>
    <ElPopover v-if="sample && isWeightPipeLine(line)" trigger="click" placement="top" :width="380">
      <template #reference>
        <ElButton link type="primary" size="small" aria-label="修改管材单根参数">单根参数</ElButton>
      </template>
      <div class="grid grid-cols-2 gap-12px">
        <label>
          <span class="mb-4px block text-secondary">每根长度</span>
          <ElInput v-model="line.raw_bar_length_m" aria-label="采购每根长度（米）" inputmode="decimal" maxlength="17">
            <template #append>米/根</template>
          </ElInput>
        </label>
        <label>
          <span class="mb-4px block text-secondary">每根标准重量</span>
          <ElInput
            v-model="line.raw_bar_weight_kg"
            aria-label="采购每根标准重量（kg）"
            inputmode="decimal"
            maxlength="19"
          >
            <template #append>kg/根</template>
          </ElInput>
        </label>
      </div>
    </ElPopover>
  </template>
  <ElInput
    v-else
    v-model="line.actual_purchase_quantity"
    :aria-label="`第 ${line.line_number} 行实际采购数量`"
    inputmode="decimal"
    placeholder="请输入数量"
    @blur="roundInput(line.set_pricing ? 4 : 2)"
  >
    <template #append>{{ line.source_unit_text || '单位未识别' }}</template>
  </ElInput>
</template>
