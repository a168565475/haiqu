<script setup lang="ts">
import { nextTick, ref, useTemplateRef } from 'vue';
import { onClickOutside } from '@vueuse/core';
import type { InputInstance } from 'element-plus';
import { useBlanks } from '../blanks';
import PhrasePop from './phrase-pop.vue';

/** 包装方式：点开挑一种，也可以自己写。填好了就是合同上那几个字 */
defineProps<{ look: string[] }>();
const value = defineModel<string>({ required: true });
const blank = useBlanks();
const editing = ref(false);
const wrap = useTemplateRef<HTMLElement>('wrap');
const input = useTemplateRef<InputInstance>('input');

async function edit() {
  editing.value = true;
  await nextTick();
  input.value?.focus();
  // 全选上，直接打字就是换一种
  input.value?.select();
}
function done(text = value.value) {
  value.value = text.trim();
  editing.value = false;
}
onClickOutside(wrap, () => editing.value && done(), { ignore: ['.phrase-popper'] });
</script>

<template>
  <span ref="wrap">
    <button
      v-if="value.trim() && !editing"
      type="button"
      class="printed"
      :class="look"
      data-testid="packing-text"
      @click="edit"
    >
      {{ value }}
    </button>
    <PhrasePop v-else kind="PACKING" :text="value" always @pick="done">
      <span v-bind="blank('packing')" class="blank is-full">
        <ElInput
          ref="input"
          v-model="value"
          type="textarea"
          autosize
          maxlength="1000"
          placeholder="挑一种，或者自己写"
          aria-label="包装方式"
          @focus="editing = true"
          @keydown.esc="done()"
          @keydown.tab="done()"
        />
      </span>
    </PhrasePop>
  </span>
</template>
