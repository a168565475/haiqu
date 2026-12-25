<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue';
import { outsourcingPriceError } from '@/utils/outsourcingPrices';
import type { AssistantPriceInput, AssistantPriceUnit, AssistantPrices } from '@/types/assistant';

/** 确认卡上的单价：本人填，服务器算金额。单价只从这里交给服务器，不进对话 */
const props = defineProps<{
  prices: AssistantPrices;
  editing: boolean;
  open: boolean;
  saving: boolean;
  /** 服务器没让过的原因 */
  error: string;
}>();
const emit = defineEmits<{ save: [prices: AssistantPriceInput[]]; edit: [on: boolean] }>();

const units: Record<AssistantPriceUnit, string> = { PIECE: '元/支', SQUARE_METER: '元/㎡' };
const form = reactive<Record<string, { price: string; unit: AssistantPriceUnit }>>({});
const checked = ref(false);

/** 按平方米算的要写出面积，不然对不上金额 */
const amountOf = (line: AssistantPrices['lines'][number]) => {
  const area = line.price_unit === 'SQUARE_METER' ? `（${line.area} ㎡）` : '';
  return `${line.name} ${line.quantity} 支${area} × ${line.unit_price} ${units[line.price_unit]}`;
};

/** 服务器那边没变就不动他正在填的，例如出错后重新取了一遍 */
watch(
  () => JSON.stringify(props.prices.lines),
  () => {
    props.prices.lines.forEach(line => (form[line.id] = { price: line.unit_price ?? '', unit: line.price_unit }));
    checked.value = false;
  },
  { immediate: true }
);

const errors = computed(() => props.prices.lines.map(line => outsourcingPriceError(form[line.id]!.price)));

function save() {
  checked.value = true;
  if (props.saving || errors.value.some(Boolean)) return;
  emit(
    'save',
    props.prices.lines.map(({ id }) => ({
      id,
      unit_price: form[id]!.price.trim(),
      price_unit: form[id]!.unit
    }))
  );
}
</script>

<template>
  <form v-if="editing" class="flex-col gap-8px" aria-label="填单价" @submit.prevent="save">
    <div v-for="(line, index) in prices.lines" :key="line.id" class="flex-col gap-4px">
      <span class="text-13px">{{ `${line.name} ${line.quantity} 支` }}</span>
      <div class="flex items-center gap-8px">
        <ElInput
          v-model="form[line.id]!.price"
          class="flex-1"
          inputmode="decimal"
          placeholder="填写单价"
          :aria-label="`${line.name}单价`"
          :disabled="saving"
        >
          <template #suffix>{{ units[form[line.id]!.unit] }}</template>
        </ElInput>
        <ElSelect
          v-if="line.by_area"
          v-model="form[line.id]!.unit"
          class="w-88px!"
          :aria-label="`${line.name}计价方式`"
          :disabled="saving"
        >
          <ElOption label="按支" value="PIECE" />
          <ElOption label="按㎡" value="SQUARE_METER" />
        </ElSelect>
      </div>
      <p v-if="checked && errors[index]" class="text-12px text-danger" role="alert">{{ errors[index] }}</p>
    </div>
    <p v-if="error" class="text-danger" role="alert">{{ error }}</p>
    <div class="flex items-center gap-8px">
      <ElButton type="primary" native-type="submit" :loading="saving">算金额</ElButton>
      <ElButton v-if="prices.total" class="ml-0!" :disabled="saving" @click="emit('edit', false)">不改了</ElButton>
    </div>
  </form>
  <div v-else-if="prices.total" class="flex-col gap-4px text-13px" aria-label="单价和金额">
    <p v-for="line in prices.lines" :key="line.id" class="flex flex-wrap justify-between gap-x-12px">
      <span>{{ amountOf(line) }}</span>
      <span>¥{{ line.amount }}</span>
    </p>
    <p class="flex items-center justify-between gap-12px">
      <ElButton v-if="open" link type="primary" :disabled="saving" @click="emit('edit', true)">改单价</ElButton>
      <b class="ml-auto font-600">合计 ¥{{ prices.total }}</b>
    </p>
  </div>
</template>
