<script setup lang="ts">
import { computed, nextTick, ref, useTemplateRef, watch } from 'vue';
import { onClickOutside } from '@vueuse/core';
import type { TemplateContent } from '@/types/businessPurchasing';
import { useBlanks } from '../blanks';
import type { Draft } from '../order-model';
import { cleanNumber } from '../paste-lines';
import { TIMINGS, depositOf, percentOf } from '../payment-model';
import type { PayTiming, Payment } from '../payment-model';

/** 第五条里的空。填好了就是合同上那句话，点一下才打开来改；比例和金额填哪个都行 */
const props = defineProps<{ total: number; template?: TemplateContent; look: string[] }>();
const form = defineModel<Draft>({ required: true });
const payment = defineModel<Payment>('payment', { required: true });
const blank = useBlanks();

const percent = ref('');
const amount = ref('');
const started = computed(() => payment.value.percent !== null || payment.value.amount !== null);
watch(
  [payment, () => props.total],
  () => {
    const rate = percentOf(payment.value, props.total);
    percent.value = rate === null ? '' : String(rate);
    const deposit = depositOf(payment.value, props.total);
    amount.value = started.value && (deposit || payment.value.percent === 0) ? String(deposit) : '';
  },
  { immediate: true }
);

const change = (values: Partial<Payment>) => {
  payment.value = { ...payment.value, ...values };
};
function setPercent(text: string) {
  const value = text.trim() === '' ? null : cleanNumber(text.replace(/[%％]/, ''), false);
  if (text.trim() && (value === null || Number(value) > 100)) {
    percent.value = String(percentOf(payment.value, props.total) ?? '');
    return;
  }
  change({ percent: value === null ? null : Number(value), amount: null });
}
function setAmount(text: string) {
  const value = text.trim() === '' ? null : cleanNumber(text, false);
  if (text.trim() && value === null) {
    amount.value = started.value ? String(depositOf(payment.value, props.total)) : '';
    return;
  }
  change({ percent: null, amount: value === null ? null : Number(value) });
}
/** 选怎么付清时，还没说定金就当不付定金 */
const setTiming = (timing: PayTiming) =>
  change(started.value || timing === 'OTHER' ? { timing } : { timing, percent: 0, amount: null });

const money = (value: number) => value.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const sentence = computed(() => {
  const { payment_term: term, deposit_overridden: overridden, taxed } = form.value;
  const { template } = props;
  if (term === 'OTHER') return form.value.payment_text.trim();
  if (!template || !term) return '';
  const kind = taxed ? 'taxed' : 'untaxed';
  if (!overridden) return template.payment_sentences[term]?.[kind] ?? '';
  const deposit = depositOf(payment.value, props.total);
  return (template.overridden_sentences[payment.value.timing]?.[kind] ?? '')
    .replace('{定金}', money(deposit))
    .replace('{余款}', money(props.total - deposit));
});

const editing = ref(false);
const wrap = useTemplateRef<HTMLElement>('wrap');
async function edit() {
  editing.value = true;
  await nextTick();
  wrap.value?.querySelector<HTMLInputElement>('input')?.select();
}
async function finish() {
  await nextTick();
  editing.value = !sentence.value;
}
/** 用 Tab 走出去也算填完；点在空白处由下面那句管 */
function leave(event: FocusEvent) {
  const next = event.relatedTarget as Node | null;
  if (next && !wrap.value?.contains(next)) finish();
}
onClickOutside(wrap, () => editing.value && finish());
</script>

<template>
  <span ref="wrap">
    <button
      v-if="sentence && !editing"
      type="button"
      class="printed"
      :class="look"
      data-testid="payment-sentence"
      @click="edit"
    >
      {{ sentence }}
    </button>
    <span v-else class="fill-panel" @focusin="editing = true" @focusout="leave" @keydown.esc="finish">
      <span class="fill-row">
        定金
        <span v-bind="blank('payment')" class="blank is-short">
          <input
            v-model="percent"
            inputmode="decimal"
            aria-label="定金比例"
            data-testid="percent"
            @change="setPercent(percent)"
            @keydown.enter="finish"
          />
        </span>
        %，或者
        <span class="blank is-money" :class="{ 'is-blank': !form.payment_term }">
          <input
            v-model="amount"
            inputmode="decimal"
            aria-label="定金金额"
            data-testid="deposit"
            @change="setAmount(amount)"
            @keydown.enter="finish"
          />
        </span>
        元
        <span class="fill-buttons">
          <ElButton
            v-for="rate in [0, 20, 30]"
            :key="rate"
            size="small"
            :type="payment.percent === rate ? 'primary' : ''"
            @click="change({ percent: rate, amount: null })"
          >
            {{ rate ? `${rate}%` : '不付定金' }}
          </ElButton>
        </span>
      </span>
      <span class="fill-row">
        余款
        <span class="fill-buttons">
          <ElButton
            v-for="row in TIMINGS"
            :key="row.value"
            size="small"
            :type="payment.timing === row.value ? 'primary' : ''"
            @click="setTiming(row.value)"
          >
            {{ row.label }}
          </ElButton>
        </span>
      </span>
      <span v-if="form.payment_term === 'OTHER'" v-bind="blank('payment_text')" class="blank is-full">
        <ElInput
          v-model="form.payment_text"
          type="textarea"
          autosize
          maxlength="1000"
          placeholder="整句写在这里，写什么印什么"
          aria-label="付款怎么写"
          data-testid="payment-text"
        />
      </span>
      <span v-else-if="sentence" class="fill-row" data-testid="payment-preview">{{ sentence }}</span>
    </span>
  </span>
</template>
