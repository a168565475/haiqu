<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { BarChart } from 'echarts/charts';
import { GridComponent, TooltipComponent } from 'echarts/components';
import { init, use } from 'echarts/core';
import type { EChartsType } from 'echarts/core';
import { CanvasRenderer } from 'echarts/renderers';
import { useThemeStore } from '@/store/modules/theme';
import type { WorkbenchSummary } from '@/types/outreach';
import { weekday } from '../workbench-display';

use([BarChart, GridComponent, TooltipComponent, CanvasRenderer]);

const props = defineProps<{ days: WorkbenchSummary['sending']['week'] }>();
const theme = useThemeStore();
const container = ref<HTMLDivElement>();
let chart: EChartsType | undefined;
let observer: ResizeObserver | undefined;

const summary = computed(
  () => `近 7 天：${props.days.map(day => `${day.date.slice(5)} 发 ${day.sent} 封、回 ${day.replied} 封`).join('；')}`
);

/** 画布不认 CSS 变量，换主题时要取新的颜色重画 */
function tokenColors(element: HTMLElement) {
  const style = getComputedStyle(element);
  const token = (name: string) => style.getPropertyValue(`--erp-color-${name}`).trim();
  return {
    sent: token('brand'),
    replied: token('success'),
    text: token('text-secondary'),
    line: token('border'),
    ink: token('text-primary'),
    surface: token('elevated')
  };
}

function render() {
  if (!chart || !container.value) return;
  const color = tokenColors(container.value);
  const bar = (name: string, fill: string, values: number[]) => ({
    name,
    type: 'bar' as const,
    barMaxWidth: 12,
    itemStyle: { color: fill, borderRadius: [2, 2, 0, 0] },
    // 0 不写数字，免得一排 0 干扰
    label: {
      show: true,
      position: 'top' as const,
      color: color.text,
      fontSize: 11,
      formatter: ({ value }: { value: unknown }) => (value ? String(value) : '')
    },
    data: values
  });
  chart.setOption(
    {
      animation: false,
      grid: { left: 4, right: 4, top: 18, bottom: 22 },
      tooltip: {
        trigger: 'axis',
        confine: true,
        backgroundColor: color.surface,
        borderColor: color.line,
        textStyle: { color: color.ink, fontSize: 12 }
      },
      xAxis: {
        type: 'category',
        data: props.days.map(day => `${day.date.slice(5)} 周${weekday(day.date)}`),
        axisTick: { show: false },
        axisLine: { lineStyle: { color: color.line } },
        axisLabel: { color: color.text, interval: 0, formatter: (value: string) => value.slice(-1) }
      },
      yAxis: { type: 'value', show: false },
      series: [
        bar(
          '发信',
          color.sent,
          props.days.map(day => day.sent)
        ),
        bar(
          '回信',
          color.replied,
          props.days.map(day => day.replied)
        )
      ]
    },
    true
  );
}

onMounted(() => {
  if (!container.value) return;
  chart = init(container.value);
  render();
  observer = new ResizeObserver(() => chart?.resize());
  observer.observe(container.value);
});
watch([() => props.days, () => theme.darkMode, () => theme.themeColor], render, { flush: 'post' });
onBeforeUnmount(() => {
  observer?.disconnect();
  chart?.dispose();
});
</script>

<template>
  <div ref="container" class="h-132px" role="img" :aria-label="summary" />
  <p class="flex justify-center gap-16px text-12px text-secondary" aria-hidden="true">
    <span class="flex-y-center gap-4px">
      <i class="size-8px rounded-2px bg-primary" />
      发信
    </span>
    <span class="flex-y-center gap-4px">
      <i class="size-8px rounded-2px bg-success" />
      回信
    </span>
  </p>
</template>
