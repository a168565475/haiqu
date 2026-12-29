<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useTemplateRef, watch } from 'vue';
import { hasEmphasis, readRuns, toggleEmphasis, writeRuns } from './emphasis';
import type { Emphasis, Run } from './emphasis';
import './rich-text.scss';

/** 直接点进去改的文字；选中几个字，上面出现“红字”“加大” */
defineProps<{ label: string; placeholder?: string }>();
const model = defineModel<string>({ required: true });
const box = useTemplateRef<HTMLElement>('box');
const selected = ref<[number, number] | null>(null);
const place = ref({ left: '0px', top: '0px' });
const state = computed(() => ({
  red: Boolean(selected.value) && hasEmphasis(model.value, selected.value!, 'red'),
  big: Boolean(selected.value) && hasEmphasis(model.value, selected.value!, 'big')
}));
let shown = '';

function paint() {
  shown = model.value;
  box.value?.replaceChildren(
    ...readRuns(shown).map(run => {
      const span = document.createElement('span');
      span.textContent = run.text;
      span.classList.toggle('is-red', run.red);
      span.classList.toggle('is-big', run.big);
      return span;
    })
  );
}

function read(): Run[] {
  const runs: Run[] = [];
  const walk = (node: Node, red: boolean, big: boolean) => {
    if (node instanceof Text) runs.push({ text: node.data, red, big });
    else if (node instanceof HTMLElement) {
      if (node.tagName === 'BR') runs.push({ text: '\n', red: false, big: false });
      const { classList } = node;
      node.childNodes.forEach(child =>
        walk(child, red || classList.contains('is-red'), big || classList.contains('is-big'))
      );
    }
  };
  box.value?.childNodes.forEach(node => walk(node, false, false));
  return runs;
}

function onInput() {
  shown = writeRuns(read());
  model.value = shown;
}

/** 浏览器会在末尾多留一个换行，离开时收掉 */
function onBlur() {
  selected.value = null;
  const tidy = writeRuns(readRuns(model.value)).replace(/\s+$/, '');
  if (tidy !== model.value) model.value = tidy;
  if (box.value && !box.value.textContent) box.value.replaceChildren();
}

function offsetOf(node: Node, offset: number) {
  const range = document.createRange();
  range.selectNodeContents(box.value!);
  range.setEnd(node, offset);
  return range.toString().length;
}

function follow() {
  const range = document.getSelection()?.rangeCount ? document.getSelection()!.getRangeAt(0) : null;
  if (!range || range.collapsed || !box.value?.contains(range.commonAncestorContainer)) {
    selected.value = null;
    return;
  }
  selected.value = [offsetOf(range.startContainer, range.startOffset), offsetOf(range.endContainer, range.endOffset)];
  const rect = range.getBoundingClientRect?.();
  if (rect) place.value = { left: `${rect.left}px`, top: `${Math.max(rect.top - 38, 4)}px` };
}

function point(position: number): [Node, number] {
  let left = position;
  for (const span of box.value!.childNodes) {
    const size = span.textContent?.length ?? 0;
    if (left <= size) return [span.firstChild ?? span, left];
    left -= size;
  }
  return [box.value!, box.value!.childNodes.length];
}

async function toggle(kind: Emphasis) {
  const range = selected.value;
  if (!range) return;
  model.value = toggleEmphasis(model.value, range, kind);
  await nextTick();
  const next = document.createRange();
  next.setStart(...point(range[0]));
  next.setEnd(...point(range[1]));
  document.getSelection()?.removeAllRanges();
  document.getSelection()?.addRange(next);
  follow();
}

const hide = () => {
  selected.value = null;
};
watch(model, value => value !== shown && paint(), { flush: 'post' });
onMounted(() => {
  paint();
  document.addEventListener('selectionchange', follow);
  window.addEventListener('scroll', hide, true);
});
onBeforeUnmount(() => {
  document.removeEventListener('selectionchange', follow);
  window.removeEventListener('scroll', hide, true);
});
</script>

<template>
  <span class="rich-text">
    <span
      ref="box"
      class="rich-text-box"
      contenteditable="plaintext-only"
      role="textbox"
      aria-multiline="true"
      :aria-label="label"
      :data-placeholder="placeholder"
      @input="onInput"
      @blur="onBlur"
    ></span>
    <Teleport to="body">
      <span
        v-if="selected"
        class="rich-text-tools"
        :style="place"
        role="toolbar"
        aria-label="选中的字"
        @mousedown.prevent
      >
        <button type="button" class="is-red" :aria-pressed="state.red" @click="toggle('red')">红字</button>
        <button type="button" :aria-pressed="state.big" @click="toggle('big')">加大</button>
      </span>
    </Teleport>
  </span>
</template>
