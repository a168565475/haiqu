<script setup lang="ts">
import { ref, useTemplateRef, watch } from 'vue';
import { onClickOutside } from '@vueuse/core';
import { readDate } from '../delivery-text';

/** 填日期的空：1.20、1月20日、2027-01-20 都认，也可以点日历。认不出就退回原来的，不猜 */
const props = defineProps<{ label: string; since: string; placeholder?: string }>();
const value = defineModel<string | null>({ required: true });
const open = ref(false);
const text = ref('');
const wrap = useTemplateRef<HTMLElement>('wrap');
watch(value, on => (text.value = on ?? ''), { immediate: true });

function accept(written = text.value) {
  open.value = false;
  if (!written.trim()) value.value = null;
  else if (written !== value.value) value.value = readDate(written, props.since) ?? value.value;
  text.value = value.value ?? '';
}
function cancel() {
  open.value = false;
  text.value = value.value ?? '';
}
function enter(event: Event) {
  open.value = true;
  if (text.value === (value.value ?? '')) (event.target as HTMLInputElement).select();
}

onClickOutside(wrap, () => open.value && accept(), { ignore: ['.date-popper'] });
</script>

<template>
  <span ref="wrap" class="date-blank">
    <ElPopover :visible="open" placement="bottom-start" width="auto" popper-class="date-popper" :show-arrow="false">
      <template #reference>
        <input
          v-model="text"
          :aria-label="label"
          :placeholder="placeholder"
          @focus="enter"
          @click="enter"
          @keydown.enter.prevent.stop="accept()"
          @keydown.tab="accept()"
          @keydown.esc="cancel"
        />
      </template>
      <ElDatePickerPanel
        :model-value="value ?? ''"
        value-format="YYYY-MM-DD"
        :border="false"
        @update:model-value="$event && accept(String($event))"
      />
    </ElPopover>
  </span>
</template>
