<script setup lang="ts">
import { onBeforeUnmount, onMounted, useTemplateRef, watch } from 'vue';
import { LineChart } from 'echarts/charts';
import { AriaComponent, GridComponent, TooltipComponent } from 'echarts/components';
import { init, use } from 'echarts/core';
import type { EChartsType } from 'echarts/core';
import { CanvasRenderer } from 'echarts/renderers';
import { useThemeStore } from '@/store/modules/theme';

/** 折线图：值为 null 的点断开不连线。颜色取全站 token，换主题色或深浅色时重画 */
const props = defineProps<{
  label: string;
  unit: string;
  points: Array<{ name: string; value: number | null; note?: string }>;
}>();

use([LineChart, AriaComponent, GridComponent, TooltipComponent, CanvasRenderer]);

const theme = useThemeStore();
const container = useTemplateRef<HTMLDivElement>('container');
let chart: EChartsType | undefined;
let observer: ResizeObserver | undefined;

const money = (value: number) => value.toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });

function tooltipText(index: number) {
  const point = props.points[index];
  if (!point) return '';
  const value = point.value === null ? '待计价' : `${money(point.value)} ${props.unit}`;
  return [`${point.name} · ${value}`, point.note].filter(Boolean).join('<br>');
}

function render() {
  if (!container.value) return;
  const style = getComputedStyle(container.value);
  const color = (name: string) => style.getPropertyValue(`--erp-color-${name}`).trim();
  const brand = color('brand');
  const label = { color: color('text-secondary'), fontSize: 12 };
  chart?.setOption(
    {
      animation: !window.matchMedia('(prefers-reduced-motion: reduce)').matches,
      aria: { enabled: true, label: { description: props.label } },
      grid: { left: 8, right: 16, top: 32, bottom: 4, containLabel: true },
      tooltip: {
        trigger: 'axis',
        confine: true,
        backgroundColor: color('elevated'),
        borderColor: color('border'),
        textStyle: { color: color('text-primary'), fontSize: 12 },
        formatter: (params: unknown) => tooltipText((params as Array<{ dataIndex: number }>)[0]?.dataIndex ?? -1)
      },
      xAxis: {
        type: 'category',
        boundaryGap: false,
        data: props.points.map(point => point.name),
        axisLabel: label,
        axisTick: { show: false },
        axisLine: { lineStyle: { color: color('border-strong') } }
      },
      yAxis: {
        type: 'value',
        name: props.unit,
        nameTextStyle: { ...label, align: 'left' },
        axisLabel: label,
        splitNumber: 3,
        splitLine: { lineStyle: { color: color('border') } }
      },
      series: [
        {
          type: 'line',
          data: props.points.map(point => point.value),
          symbol: 'circle',
          symbolSize: 6,
          lineStyle: { color: brand, width: 2 },
          itemStyle: { color: brand },
          areaStyle: { color: brand, opacity: 0.08 }
        }
      ]
    },
    true
  );
}

onMounted(() => {
  chart = init(container.value, undefined, { renderer: 'canvas' });
  render();
  observer = new ResizeObserver(() => chart?.resize());
  if (container.value) observer.observe(container.value);
});
watch([() => props.points, () => props.unit, () => theme.darkMode, () => theme.themeColor], render, { flush: 'post' });
onBeforeUnmount(() => {
  observer?.disconnect();
  chart?.dispose();
});
</script>

<template>
  <div ref="container" class="h-220px w-full" role="img" :aria-label="label"></div>
</template>
