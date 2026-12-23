import type { EChartsOption } from 'echarts';
import type { MovementDay, QualityDay, ReportDay } from '@/types/boards';
import { percentOf, shortDate } from './format';
import { boardPalette as palette } from './palette';

const font = { fontFamily: 'inherit', fontSize: 13 };
const axisText = { ...font, color: palette.muted };
const barFill = {
  type: 'linear' as const,
  x: 0,
  y: 0,
  x2: 0,
  y2: 1,
  colorStops: [
    { offset: 0, color: '#61dcff' },
    { offset: 1, color: 'rgba(37, 79, 148, .35)' }
  ]
};
const areaFill = {
  ...barFill,
  colorStops: [
    { offset: 0, color: 'rgba(117, 230, 255, .32)' },
    { offset: 1, color: 'rgba(117, 230, 255, 0)' }
  ]
};
const tooltip = {
  trigger: 'axis' as const,
  confine: true,
  backgroundColor: palette['panel-deep'],
  borderColor: palette.line,
  textStyle: { ...font, color: palette.text }
};

const valueAxis = (name: string, unit = '') => ({
  type: 'value' as const,
  name,
  nameTextStyle: axisText,
  axisLabel: { ...axisText, formatter: `{value}${unit}` },
  axisLine: { show: false },
  axisTick: { show: false },
  splitNumber: 4,
  splitLine: { show: !unit, lineStyle: { color: palette.line, opacity: 0.35, type: 'dashed' as const } }
});

interface TrendBase {
  description: string;
  days: string[];
  legend: boolean;
}

const trendBase = ({ description, days, legend }: TrendBase): EChartsOption => ({
  aria: { enabled: true, label: { description } },
  animationDuration: 1100,
  animationEasing: 'cubicOut',
  animationDelay: (index: number) => index * 35,
  textStyle: font,
  tooltip,
  legend: {
    show: legend,
    top: 0,
    itemWidth: 12,
    itemHeight: 8,
    itemGap: 20,
    textStyle: { ...font, color: palette.soft }
  },
  grid: { left: 8, right: 8, top: 34, bottom: 2, outerBoundsMode: 'same', outerBoundsContain: 'axisLabel' },
  xAxis: {
    type: 'category',
    data: days,
    axisLabel: axisText,
    axisLine: { lineStyle: { color: palette.line } },
    axisTick: { show: false }
  }
});

interface BarLine {
  description: string;
  days: string[];
  bar: { name: string; axis: string; values: number[] };
  rate: { name: string; values: Array<number | null> };
}

/** 柱形表示数量，折线表示比率 */
const barLineOption = ({ description, days, bar, rate }: BarLine): EChartsOption => ({
  ...trendBase({ description, days, legend: true }),
  yAxis: [valueAxis(bar.axis), valueAxis(rate.name, '%')],
  series: [
    {
      name: bar.name,
      type: 'bar',
      barMaxWidth: 16,
      itemStyle: { color: barFill, borderRadius: [4, 4, 0, 0] },
      data: bar.values
    },
    {
      name: rate.name,
      type: 'line',
      yAxisIndex: 1,
      symbol: 'circle',
      symbolSize: 5,
      itemStyle: { color: palette.amber },
      lineStyle: { color: palette.amber, width: 2 },
      tooltip: { valueFormatter: value => (typeof value === 'number' ? `${value}%` : '—') },
      data: rate.values
    }
  ]
});

const dayLabels = (rows: Array<{ date: string }>) => rows.map(row => shortDate(row.date));

export const defectTrendOption = (daily: QualityDay[]) =>
  barLineOption({
    description: '本月每天检验外发回货得出的不良数和不良率；当天没有检验时没有不良率。',
    days: dayLabels(daily),
    bar: { name: '不良数', axis: '数量', values: daily.map(day => day.defective) },
    rate: { name: '不良率', values: daily.map(day => (day.checked ? percentOf(day.defective, day.checked) : null)) }
  });

export const movementTrendOption = (direction: '入库' | '出库', daily: MovementDay[]) =>
  barLineOption({
    description: `本月每天的${direction}笔数和较前一日增长率；前一日为零时没有增长率。`,
    days: dayLabels(daily),
    bar: { name: `${direction}笔数`, axis: '笔数', values: daily.map(day => day.count) },
    rate: {
      name: '增长率',
      values: daily.map((day, index) => {
        const previous = daily[index - 1]?.count;
        return previous ? percentOf(day.count - previous, previous) : null;
      })
    }
  });

/** 今日这一点由 board-chart 叠加呼吸光点 */
export const outputToday = (daily: ReportDay[]) => ({ index: daily.length - 1, value: daily.at(-1)?.quantity ?? 0 });

export const outputTrendOption = (daily: ReportDay[]): EChartsOption => ({
  ...trendBase({ description: '本月每天的报工数量。', days: dayLabels(daily), legend: false }),
  grid: { left: 8, right: 30, top: 34, bottom: 2, outerBoundsMode: 'same', outerBoundsContain: 'axisLabel' },
  yAxis: valueAxis('报工数量'),
  series: [
    {
      name: '报工数量',
      type: 'line',
      smooth: 0.3,
      smoothMonotone: 'x',
      showSymbol: false,
      itemStyle: { color: palette.cyan },
      lineStyle: { color: palette.cyan, width: 2.5 },
      areaStyle: { color: areaFill },
      data: daily.map(day => day.quantity)
    }
  ]
});
