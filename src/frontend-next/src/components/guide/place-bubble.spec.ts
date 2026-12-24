import { describe, expect, it } from 'vitest';
import { placeBubble } from './place-bubble';

const view = { width: 1366, height: 768 };
const bubble = { width: 300, height: 100 };

describe('引导气泡的位置', () => {
  it('上方放得下就放上方，和目标左边对齐', () => {
    expect(placeBubble({ x: 400, y: 300, width: 200, height: 32 }, bubble, { view })).toEqual({ x: 400, y: 186 });
  });
  it('上方放不下时放右边', () => {
    expect(placeBubble({ x: 400, y: 40, width: 200, height: 32 }, bubble, { view })).toEqual({ x: 614, y: 40 });
  });
  it('展开的下拉占了上方时换一边，不盖住选项', () => {
    const target = { x: 400, y: 600, width: 200, height: 32 };
    const dropdown = { x: 400, y: 320, width: 260, height: 270 };
    expect(placeBubble(target, bubble, { view, avoid: dropdown })).toEqual({ x: 614, y: 600 });
  });
  it('目标占满窗口时压在它的右下角，不挡左边的名称', () => {
    const table = { x: 40, y: 80, width: 1350, height: 640 };
    expect(placeBubble(table, bubble, { view: { width: 1440, height: 760 } })).toEqual({ x: 1076, y: 606 });
  });
  it('目标铺满屏幕时仍留在屏幕内', () => {
    const { x, y } = placeBubble({ x: 0, y: 0, width: 1366, height: 768 }, bubble, { view });
    expect(x).toBeGreaterThanOrEqual(12);
    expect(y + bubble.height).toBeLessThanOrEqual(756);
  });
  it('没有目标时放在下方正中', () => {
    expect(placeBubble(null, bubble, { view })).toEqual({ x: 533, y: 592 });
  });
});
