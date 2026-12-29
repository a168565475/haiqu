<script setup lang="ts">
import { computed, nextTick, ref, useTemplateRef, watch } from 'vue';
import { onClickOutside } from '@vueuse/core';
import { useBlanks } from '../blanks';
import { readDelivery } from '../delivery-text';
import type { DeliveryReading } from '../delivery-text';
import { deliverySentence } from '../order-model';
import type { Draft } from '../order-model';
import DeliveryPicker from './delivery-picker.vue';

/** 第二条里的空。填好了就是合同上那句话，点一下才变回输入框 */
const props = defineProps<{ hasDeposit: boolean; look: string[] }>();
const emit = defineEmits<{ read: [reading: DeliveryReading] }>();
const form = defineModel<Draft>({ required: true });
const blank = useBlanks();
const open = ref(false);
const text = ref('');
const input = useTemplateRef<HTMLInputElement>('input');
const wrap = useTemplateRef<HTMLElement>('wrap');

/** 输入框里显示的短写法 */
const written = computed(() => {
  const { delivery_kind: kind, delivery_days: count, batches } = form.value;
  if (kind === 'BATCHES' && batches.length) return `分${batches.length}批`;
  if (kind === 'AFTER_READY') return count ? `${count}天` : '';
  return deliverySentence(form.value, props.hasDeposit).replace(/。$/, '');
});
const sentence = computed(() => deliverySentence(form.value, props.hasDeposit));
watch(written, value => (text.value = value), { immediate: true });

const today = computed(() => form.value.signed_on ?? new Date().toISOString().slice(0, 10));
const typed = computed(() => (text.value === written.value ? null : readDelivery(text.value, today.value)));
/** 边打边告诉他合同上会怎么写 */
const preview = computed(() => {
  if (!typed.value) return '';
  if (typed.value.kind === 'BATCHES') return `分${typed.value.count}批交货`;
  const { kind, on, days, text: words } = typed.value;
  return deliverySentence(
    { delivery_kind: kind, delivery_on: on, delivery_days: days, delivery_text: words, batches: [] },
    props.hasDeposit
  );
});

function accept(value = text.value) {
  open.value = false;
  const reading = value === written.value ? null : readDelivery(value, today.value);
  if (reading) emit('read', reading);
  else text.value = written.value;
}
function cancel() {
  open.value = false;
  text.value = written.value;
}
/** 点进来就全选，直接打新的；正在打字时再点，不打断 */
function enter(event: Event) {
  open.value = true;
  if (text.value === written.value) (event.target as HTMLInputElement).select();
}
async function edit() {
  open.value = true;
  await nextTick();
  input.value?.focus();
}

onClickOutside(wrap, () => open.value && accept(), { ignore: ['.delivery-popper'] });
</script>

<template>
  <span ref="wrap">
    <button
      v-if="sentence && !open"
      type="button"
      class="printed"
      :class="look"
      data-testid="delivery-text"
      @click="edit"
    >
      {{ sentence }}
    </button>
    <ElPopover
      v-else
      :visible="open"
      placement="bottom-start"
      :width="470"
      popper-class="delivery-popper"
      :show-arrow="false"
    >
      <template #reference>
        <span v-bind="blank('delivery')" class="blank is-wide">
          <input
            ref="input"
            v-model="text"
            aria-label="交期"
            placeholder="1.15、45天、3月左右、分3批"
            data-testid="delivery"
            @focus="enter"
            @click="enter"
            @keydown.enter.prevent="accept()"
            @keydown.esc="cancel"
            @keydown.tab="accept()"
          />
        </span>
      </template>
      <p v-if="preview" class="delivery-preview" data-testid="delivery-preview">{{ preview }}</p>
      <DeliveryPicker
        :kind="typed?.kind ?? form.delivery_kind"
        :on="form.delivery_on"
        :days="form.delivery_days"
        :since="today"
        :has-deposit="hasDeposit"
        @pick="accept"
      />
    </ElPopover>
  </span>
</template>
