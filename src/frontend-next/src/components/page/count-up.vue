<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';

/** 数字滚动到目标值；数值变化时从当前显示的数继续滚 */
const props = defineProps<{ value: string | number }>();
const duration = 1100;
const text = computed(() => String(props.value));
const target = computed(() => Number.parseFloat(text.value));
const decimals = computed(() => text.value.match(/\.(\d+)/)?.[1]?.length ?? 0);
const unit = computed(() => (text.value.endsWith('%') ? '%' : ''));
const shown = ref(0);
let frame = 0;
let settle = 0;

function play() {
  cancelAnimationFrame(frame);
  clearTimeout(settle);
  const from = shown.value;
  const still = document.hidden || !window.matchMedia || window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (still) {
    shown.value = target.value;
    return;
  }
  let begun: number | undefined;
  const move = (time: number) => {
    begun ??= time;
    const progress = Math.min((time - begun) / duration, 1);
    shown.value = from + (target.value - from) * (1 - (1 - progress) ** 4);
    if (progress < 1) frame = requestAnimationFrame(move);
  };
  frame = requestAnimationFrame(move);
  // 窗口被挡住时浏览器会停掉动画，到点直接显示真实数字，不能停在半路
  settle = window.setTimeout(() => {
    cancelAnimationFrame(frame);
    shown.value = target.value;
  }, duration + 200);
}

onMounted(play);
watch(target, play);
onBeforeUnmount(() => {
  cancelAnimationFrame(frame);
  clearTimeout(settle);
});
</script>

<template>
  <span role="text" :aria-label="text">
    {{ shown.toFixed(decimals) }}
    <small v-if="unit">{{ unit }}</small>
  </span>
</template>

<style scoped>
small {
  margin-left: -2px;
  font-size: 0.55em;
}
</style>
