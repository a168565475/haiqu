/** 看板的全部颜色。看板固定深色，不跟随后台的明暗和配色；CSS 里用 var(--board-*)，图表直接取值 */
export const boardPalette = {
  ink: '#050b18',
  panel: '#10223a',
  'panel-deep': '#091426',
  line: '#35547c',
  text: '#e7f1ff',
  soft: '#a9bfdb',
  muted: '#7f9abc',
  cyan: '#75e6ff',
  blue: '#4f93ff',
  violet: '#a39bff',
  amber: '#f2bd7e',
  coral: '#ff8e8e'
};

export const boardVariables = Object.fromEntries(
  Object.entries(boardPalette).map(([name, color]) => [`--board-${name}`, color])
);

const leadingColors = [
  boardPalette.cyan,
  boardPalette.blue,
  boardPalette.violet,
  '#d3a4f5',
  boardPalette.amber,
  boardPalette.coral
];
const restColors = ['#6f8fbb', '#64829f', '#5a76a0', '#506a92', '#476084', '#3f5676', '#384d6b'];

/** 占比图配色：前六项各一种颜色，其余用渐暗的灰蓝，避免十几种颜色抢眼 */
export const shareColor = (index: number) =>
  leadingColors[index] ?? restColors[Math.min(index - leadingColors.length, restColors.length - 1)];
