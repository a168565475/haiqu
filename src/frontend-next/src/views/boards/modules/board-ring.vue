<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue';
import { shareColor } from '../palette';
import type { BoardShare } from '../types';

/** 占比环：中间依次报出每一项的名称和占比，右侧列出全部，大屏前没人操作也看得到 */
const props = withDefaults(defineProps<{ rows: BoardShare[]; label: string; empty?: string }>(), {
  empty: '暂无记录'
});
const active = ref(0);
const hovered = ref(false);
let timer: ReturnType<typeof setInterval> | undefined;

const total = computed(() => props.rows.reduce((sum, row) => sum + row.value, 0));
const shares = computed(() => {
  let start = 0;
  return props.rows.map((row, index) => {
    const percent = total.value ? (row.value / total.value) * 100 : 0;
    const share = { ...row, percent, start, color: shareColor(index) };
    start += percent;
    return share;
  });
});
const current = computed(() => shares.value[active.value] ?? shares.value[0]);

/** 轮流报有数量的项，跳过 0 */
function next() {
  const { length } = props.rows;
  const steps = Array.from({ length }, (_, step) => (active.value + step + 1) % length);
  active.value = steps.find(index => props.rows[index]!.value > 0) ?? 0;
}

function focusOn(index: number) {
  active.value = index;
  hovered.value = true;
}

onMounted(() => {
  timer = setInterval(() => {
    if (!hovered.value && !document.hidden && props.rows.length) next();
  }, 2800);
});
onBeforeUnmount(() => clearInterval(timer));
</script>

<template>
  <div class="board-ring" :class="{ 'is-dense': rows.length > 8 }" :aria-label="label" @mouseleave="hovered = false">
    <div v-if="current" class="ring-figure" aria-hidden="true">
      <svg viewBox="0 0 200 200">
        <circle
          v-for="(share, index) in shares"
          :key="share.name"
          cx="100"
          cy="100"
          r="82"
          pathLength="100"
          :class="{ 'is-active': index === active }"
          :stroke="share.value ? share.color : 'none'"
          :stroke-dasharray="`${Math.max(share.percent - 0.5, 0.3)} 100`"
          :stroke-dashoffset="-share.start"
          @mouseenter="focusOn(index)"
        />
      </svg>
      <div class="ring-center">
        <strong>
          {{ current.percent.toFixed(1) }}
          <small>%</small>
        </strong>
        <span>{{ current.name }}</span>
      </div>
    </div>
    <ul>
      <li
        v-for="(share, index) in shares"
        :key="share.name"
        :class="{ 'is-active': index === active }"
        @mouseenter="focusOn(index)"
      >
        <i :style="{ background: share.color }"></i>
        <span>{{ share.name }}</span>
        <em v-if="rows.length <= 8">{{ share.percent.toFixed(1) }}%</em>
        <b>{{ share.value }}</b>
      </li>
    </ul>
    <p v-if="!rows.length" class="board-empty">{{ empty }}</p>
  </div>
</template>

<style scoped lang="scss">
.board-ring {
  display: flex;
  align-items: center;
  gap: 40px;
  height: 100%;
  padding: 0 40px;

  &.is-dense {
    gap: 22px;
    padding: 0;
  }
}

.ring-figure {
  position: relative;
  flex: none;
  height: 100%;
  max-height: 224px;
  aspect-ratio: 1;
}

svg {
  width: 100%;
  height: 100%;
  overflow: visible;
  transform: rotate(-90deg);
  animation: ring-in 1.1s cubic-bezier(0.2, 0.7, 0.2, 1) both;
}

circle {
  fill: none;
  opacity: 0.62;
  stroke-width: 17;
  transition:
    opacity 0.35s,
    stroke-width 0.35s;

  &.is-active {
    opacity: 1;
    stroke-width: 25;
  }
}

.ring-center {
  position: absolute;
  inset: 0;
  display: grid;
  gap: 8px;
  align-content: center;
  justify-items: center;
  pointer-events: none;

  strong {
    font-size: 28px;
    font-weight: 500;
    line-height: 1;
    font-variant-numeric: tabular-nums;
  }

  small {
    margin-left: -4px;
    font-size: 15px;
  }

  span {
    color: var(--board-soft);
    font-size: 14px;
    line-height: 1;
  }
}

ul {
  display: grid;
  flex: 1;
  gap: 6px;
  padding: 0;
  margin: 0;
  list-style: none;
}

li {
  display: flex;
  align-items: center;
  gap: 10px;
  height: 36px;
  padding: 0 12px;
  color: var(--board-soft);
  font-size: 15px;
  border-radius: 7px;
  transition:
    background-color 0.35s,
    color 0.35s;

  &.is-active {
    color: var(--board-text);
    background: rgb(39 92 140 / 38%);
  }

  i {
    width: 9px;
    height: 9px;
    border-radius: 3px;
  }

  span {
    flex: 1;
    white-space: nowrap;
  }

  em {
    color: var(--board-muted);
    font-style: normal;
  }

  b {
    min-width: 46px;
    color: var(--board-text);
    font-weight: 500;
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
}

.is-dense {
  ul {
    grid-template-rows: repeat(8, 1fr);
    grid-auto-flow: column;
    grid-auto-columns: 1fr;
    gap: 0 6px;
  }

  li {
    gap: 7px;
    height: 23px;
    padding: 0 8px;
    font-size: 14px;
  }

  b {
    min-width: 18px;
  }
}

@keyframes ring-in {
  from {
    opacity: 0;
    transform: rotate(-210deg) scale(0.86);
  }
}
</style>
