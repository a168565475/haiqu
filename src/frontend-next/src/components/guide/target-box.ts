import type { Box } from './place-bubble';

const toBox = ({ x, y, width, height }: DOMRect): Box => ({ x, y, width, height });

function intersect(a: Box, b: Box): Box | null {
  const x = Math.max(a.x, b.x);
  const y = Math.max(a.y, b.y);
  const width = Math.min(a.x + a.width, b.x + b.width) - x;
  const height = Math.min(a.y + a.height, b.y + b.height) - y;
  return width > 0 && height > 0 ? { x, y, width, height } : null;
}

/** 目标周围会挡住它的东西；只在换目标时找一次，之后每帧直接量 */
export interface TargetFrame {
  /** 会把内容裁掉的外层 */
  parents: Element[];
  /** 表格左右两侧的固定列，横向滚动时盖在普通列上面 */
  left?: Element;
  right?: Element;
}

export function targetFrame(element: Element): TargetFrame {
  const parents: Element[] = [];
  for (let parent = element.parentElement; parent && parent !== document.body; parent = parent.parentElement) {
    const { overflowX, overflowY } = getComputedStyle(parent);
    if ([overflowX, overflowY].some(value => value && value !== 'visible')) parents.push(parent);
  }
  const cell = element.closest('td, th');
  const isFixed = (item: Element, side: 'left' | 'right') => {
    if (item.classList.contains(`el-table-fixed-column--${side}`)) return true;
    const style = getComputedStyle(item);
    return style.position === 'sticky' && Boolean(style[side]) && style[side] !== 'auto';
  };
  if (!cell || isFixed(cell, 'left') || isFixed(cell, 'right')) return { parents };
  const cells = [...(cell.parentElement?.children ?? [])];
  return {
    parents,
    left: cells.filter(item => isFixed(item, 'left')).at(-1),
    right: cells.find(item => isFixed(item, 'right'))
  };
}

const freeSides = ({ left, right }: TargetFrame) => ({
  from: left ? left.getBoundingClientRect().right : 0,
  to: right ? right.getBoundingClientRect().left : window.innerWidth
});

/** 目标在屏幕上看得见的部分；滚出可视范围、被固定列挡住或窗口已隐藏时返回空 */
export function visibleBox(element: Element, frame: TargetFrame): Box | null {
  const whole = element.getBoundingClientRect();
  if (!whole.width || !whole.height) return null;
  const { from, to } = freeSides(frame);
  const free = { x: from, y: 0, width: to - from, height: window.innerHeight };
  return frame.parents.reduce<Box | null>(
    (box, parent) => box && intersect(box, toBox(parent.getBoundingClientRect())),
    intersect(toBox(whole), free)
  );
}

const isClipped = (element: Element, box: Box | null) => {
  const { width, height } = element.getBoundingClientRect();
  return !box || box.width < Math.min(width, window.innerWidth) - 1 || box.height < Math.min(height, 200) - 1;
};

/** 目标没露全时滚到眼前。表格横向只滚表体，表头会跟着走 */
export function reveal(element: Element, frame: TargetFrame, behavior: ScrollBehavior = 'smooth') {
  if (!isClipped(element, visibleBox(element, frame))) return;
  const row = element.closest('tr');
  const table = row?.closest('.el-table');
  const body = table
    ? table.querySelector('.el-table__body-wrapper .el-scrollbar__wrap')
    : frame.parents.find(parent => parent.scrollWidth > parent.clientWidth + 1);
  if (!row || !body) {
    element.scrollIntoView?.({ block: 'nearest', inline: 'nearest', behavior });
    return;
  }
  const { from, to } = freeSides(frame);
  const area = body.getBoundingClientRect();
  const box = element.getBoundingClientRect();
  const past = box.right + 8 - Math.min(to, area.right);
  const before = box.left - 8 - Math.max(from, area.left);
  const shift = past > 0 ? past : Math.min(before, 0);
  // 同一个滚动区不能同时做两次平滑滚动
  row.scrollIntoView?.({ block: 'nearest', inline: 'nearest', behavior: shift ? 'auto' : behavior });
  if (shift) body.scrollBy?.({ left: shift, behavior });
}

/** 目标里正展开的下拉列表，气泡要避开它 */
export function openedDropdown(trigger: Element | null): Box | null {
  if (trigger?.getAttribute('aria-expanded') !== 'true') return null;
  const popper = document.getElementById(trigger.getAttribute('aria-controls') ?? '')?.closest('.el-popper');
  return popper ? toBox(popper.getBoundingClientRect()) : null;
}
