import { afterEach, describe, expect, it, vi } from 'vitest';
import { reveal, targetFrame, visibleBox } from './target-box';

/** 表体可视范围 200～1000；左侧固定列到 300，右侧固定列从 800 开始 */
function buildTable(x: number) {
  document.body.innerHTML = `
    <div class="el-table"><div class="el-table__body-wrapper"><div class="el-scrollbar__wrap"><table><tbody><tr>
      <td class="el-table-fixed-column--left"></td>
      <td><input id="target"></td>
      <td class="el-table-fixed-column--right"><input id="fixed"></td>
    </tr></tbody></table></div></div></div>`;
  const place = (selector: string, left: number, width: number) => {
    const element = document.querySelector(selector)!;
    element.getBoundingClientRect = () => new DOMRect(left, 100, width, 32);
    return element;
  };
  place('.el-table-fixed-column--left', 200, 100);
  place('.el-table-fixed-column--right', 800, 200);
  const body = place('.el-scrollbar__wrap', 200, 800);
  const scroll = vi.fn();
  body.scrollBy = scroll as typeof body.scrollBy;
  return { target: place('#target', x, 120), fixed: place('#fixed', 820, 120), scroll };
}
afterEach(() => {
  document.body.innerHTML = '';
});

describe('表格里要填的格子', () => {
  it('被右侧固定列挡住时，横着滚到露出来', () => {
    const { target, scroll } = buildTable(850);
    const frame = targetFrame(target);
    expect(visibleBox(target, frame)).toBeNull();
    reveal(target, frame);
    expect(scroll).toHaveBeenCalledWith({ left: 178, behavior: 'smooth' });
  });

  it('被左侧固定列挡住一半时往回滚；露全了就不动', () => {
    const half = buildTable(250);
    expect(visibleBox(half.target, targetFrame(half.target))).toMatchObject({ x: 300, width: 70 });
    reveal(half.target, targetFrame(half.target));
    expect(half.scroll).toHaveBeenCalledWith({ left: -58, behavior: 'smooth' });

    const whole = buildTable(500);
    reveal(whole.target, targetFrame(whole.target));
    expect(whole.scroll).not.toHaveBeenCalled();
  });

  it('本来就在固定列里的不受影响', () => {
    const { fixed } = buildTable(500);
    expect(visibleBox(fixed, targetFrame(fixed))).toMatchObject({ x: 820, width: 120 });
  });
});
