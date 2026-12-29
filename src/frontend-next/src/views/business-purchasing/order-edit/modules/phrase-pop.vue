<script setup lang="ts">
import { computed, ref, shallowRef } from 'vue';
import { matchPhrases, usePhrases } from '../phrases';
import type { PhraseSource } from '../phrases';

/** 套在输入框外面：点进去列出常用的，点一条就填上；照样可以自己打字 */
const props = defineProps<{
  kind: PhraseSource;
  text: string;
  label?: string;
  always?: boolean;
  used?: string[];
}>();
const emit = defineEmits<{ pick: [text: string] }>();
const phrases = usePhrases();
const anchor = shallowRef<HTMLElement>();
const open = ref(false);
const typed = ref(false);
const rows = computed(() => {
  if (!open.value) return [];
  const { kind, text, label, always, used } = props;
  return matchPhrases(phrases?.value ?? [], { kind, text, label, always, used, typed: typed.value });
});

function enter(event: FocusEvent) {
  anchor.value = event.target as HTMLElement;
  typed.value = false;
  open.value = true;
}
function write() {
  typed.value = true;
  open.value = true;
}
function pick(text: string) {
  open.value = false;
  emit('pick', text);
}
</script>

<template>
  <span class="contents" @focusin="enter" @focusout="open = false" @input="write" @keydown.esc="open = false">
    <slot />
  </span>
  <ElPopover
    v-if="rows.length"
    :visible="true"
    :virtual-ref="anchor"
    virtual-triggering
    placement="bottom-start"
    :width="400"
    popper-class="phrase-popper"
    :show-arrow="false"
  >
    <ul @mousedown.prevent>
      <li v-for="row in rows" :key="row">
        <button type="button" tabindex="-1" :title="row" :aria-pressed="row === text" @click="pick(row)">
          {{ row }}
        </button>
      </li>
    </ul>
  </ElPopover>
</template>
