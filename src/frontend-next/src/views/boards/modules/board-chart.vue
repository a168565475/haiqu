<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue';
import type { EChartsOption } from 'echarts';
import { BarChart, LineChart } from 'echarts/charts';
import { AriaComponent, GridComponent, LegendComponent, TooltipComponent } from 'echarts/components';
import { init, use } from 'echarts/core';
import type { EChartsType } from 'echarts/core';
import { CanvasRenderer } from 'echarts/renderers';

use([BarChart, LineChart, AriaComponent, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer]);

/** today：在今日数据点上叠加呼吸光点。用 CSS 做，图表本身不必一直重画 */
const props = defineProps<{ option: EChartsOption; label: string; today?: { index: number; value: number } }>();
const container = ref<HTMLDivElement>();
const point = ref<{ left: string; top: string }>();
let chart: EChartsType | undefined;
let observer: ResizeObserver | undefined;

function placePoint() {
  if (!chart || !props.today) return;
  const [left, top] = chart.convertToPixel({ gridIndex: 0 }, [props.today.index, props.today.value]) as number[];
  point.value = { left: `${left}px`, top: `${top}px` };
}

function render() {
  const animation = !window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  chart?.setOption({ ...props.option, animation }, true);
  placePoint();
}

onMounted(() => {
  // 看板整体缩放显示，按两倍像素绘制，投到大屏上文字不发虚
  chart = init(container.value!, undefined, {
    renderer: 'canvas',
    devicePixelRatio: Math.max(window.devicePixelRatio, 2)
  });
  render();
  observer = new ResizeObserver(() => {
    chart?.resize();
    placePoint();
  });
  observer.observe(container.value!);
});
watch(() => props.option, render);
onBeforeUnmount(() => {
  observer?.disconnect();
  chart?.dispose();
});
</script>

<template>
  <div class="relative h-full">
    <div ref="container" class="h-full" role="img" :aria-label="label"></div>
    <span v-if="point" class="today-point" :style="point" aria-hidden="true">
      <i></i>
      <b>{{ today?.value }}</b>
    </span>
  </div>
</template>

<style scoped lang="scss">
.today-point {
  position: absolute;
  pointer-events: none;
  animation: point-in 0.4s 1.2s both;

  &::before,
  i {
    position: absolute;
    left: -5px;
    top: -5px;
    width: 10px;
    height: 10px;
    content: '';
    background: var(--board-cyan);
    border-radius: 50%;
  }

  i {
    animation: point-breathe 2.4s ease-out infinite;
  }

  b {
    position: absolute;
    right: -26px;
    bottom: 11px;
    color: var(--board-cyan);
    font-size: 15px;
    font-weight: 500;
    line-height: 1;
  }
}

@keyframes point-in {
  from {
    opacity: 0;
  }
}

@keyframes point-breathe {
  from {
    opacity: 0.6;
  }

  to {
    opacity: 0;
    transform: scale(3.6);
  }
}
</style>
