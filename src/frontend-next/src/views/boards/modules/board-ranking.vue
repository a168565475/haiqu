<script setup lang="ts">
import { computed, ref, watch } from 'vue';
import type { BoardShare } from '../types';
import { useStepScroll } from '../use-step-scroll';

const props = withDefaults(defineProps<{ rows: BoardShare[]; label: string; empty?: string }>(), {
  empty: '暂无记录'
});
const viewport = ref<HTMLElement>();
const content = ref<HTMLElement[]>();
const sortedRows = computed(() => [...props.rows].sort((left, right) => right.value - left.value));
const maximum = computed(() => Math.max(1, ...props.rows.map(row => row.value)));
const { looping, pauseEvents, reset } = useStepScroll(
  viewport,
  computed(() => content.value?.[0]),
  { interval: 3200 }
);
watch(sortedRows, reset, { flush: 'post' });
</script>

<template>
  <div
    ref="viewport"
    class="board-scroll"
    :style="{ '--rows': rows.length }"
    tabindex="0"
    :aria-label="`${label}，可滚动；停留时暂停轮播`"
    v-on="pauseEvents"
  >
    <ol
      v-for="copy in looping ? 2 : 1"
      :key="copy"
      ref="content"
      :aria-hidden="copy === 2 || undefined"
      :inert="copy === 2"
    >
      <li v-for="(row, index) in sortedRows" :key="row.id ?? row.name" :class="{ 'is-leading': index < 3 }">
        <span class="rank">{{ index + 1 }}</span>
        <span class="name" :title="row.name">{{ row.name }}</span>
        <span
          class="track"
          role="meter"
          :aria-label="`${row.name}${label}`"
          :aria-valuemin="0"
          :aria-valuemax="maximum"
          :aria-valuenow="row.value"
        >
          <i :style="{ width: `${(row.value / maximum) * 100}%`, animationDelay: `${index * 0.08}s` }"></i>
        </span>
        <b>{{ row.value }}</b>
      </li>
    </ol>
    <p v-if="!rows.length" class="board-empty">{{ empty }}</p>
  </div>
</template>

<style scoped lang="scss">
.board-scroll {
  container-type: size;
}

ol {
  padding: 0;
  margin: 0;
  list-style: none;
}

li {
  display: grid;
  grid-template-columns: 24px 96px minmax(0, 1fr) 52px;
  align-items: center;
  gap: 12px;

  /* 行高按条数分配，尽量一屏放完；条数多到放不下才轮播 */
  height: clamp(28px, 100cqh / var(--rows), 40px);
  font-size: 15px;
}

.rank {
  display: grid;
  place-items: center;
  height: 22px;
  color: var(--board-muted);
  font-size: 13px;
  font-variant-numeric: tabular-nums;
  border: 1px solid rgb(53 84 124 / 70%);
  border-radius: 7px;
}

.is-leading .rank {
  color: var(--board-cyan);
  background: rgb(39 125 206 / 24%);
  border-color: rgb(83 190 255 / 55%);
}

.name {
  overflow: hidden;
  color: var(--board-soft);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.track {
  height: 8px;
  overflow: hidden;
  background: rgb(38 66 102 / 50%);
  border-radius: 8px;

  i {
    display: block;
    height: 100%;
    background: linear-gradient(90deg, #2c4f86, #4a78b8);
    border-radius: 8px;
    transform-origin: left;
    animation: bar-grow 1s cubic-bezier(0.2, 0.7, 0.2, 1) both;
  }
}

.is-leading .track i {
  background: linear-gradient(90deg, #397ce6, #76e5ff);
}

b {
  color: var(--board-text);
  font-size: 18px;
  font-weight: 500;
  text-align: right;
  font-variant-numeric: tabular-nums;
}

@keyframes bar-grow {
  from {
    transform: scaleX(0);
  }
}
</style>
