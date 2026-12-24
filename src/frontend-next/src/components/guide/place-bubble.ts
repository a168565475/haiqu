export interface Box {
  x: number;
  y: number;
  width: number;
  height: number;
}
export type Size = Pick<Box, 'width' | 'height'>;

const GAP = 14;
const MARGIN = 12;

const overlaps = (a: Box, b: Box) =>
  a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;

const clamp = (value: number, max: number) => Math.min(Math.max(value, MARGIN), Math.max(MARGIN, max));

/**
 * 气泡放在目标旁边，依次试上、右、左、下，不盖住目标和展开的下拉（avoid）。
 * 没有目标时放在屏幕下方正中；目标太大、四边都放不下时，压在它的右下角，左边的名称还看得见。
 */
export function placeBubble(target: Box | null, bubble: Size, { view, avoid }: { view: Size; avoid?: Box | null }) {
  const maxX = view.width - bubble.width - MARGIN;
  const maxY = view.height - bubble.height - MARGIN;
  if (!target) return { x: clamp((view.width - bubble.width) / 2, maxX), y: clamp(maxY - 64, maxY) };

  const alignedX = clamp(target.x, maxX);
  const alignedY = clamp(target.y, maxY);
  const spots = [
    { x: alignedX, y: target.y - bubble.height - GAP },
    { x: target.x + target.width + GAP, y: alignedY },
    { x: target.x - bubble.width - GAP, y: alignedY },
    { x: alignedX, y: target.y + target.height + GAP }
  ];
  const inside = (spot: { x: number; y: number }) =>
    spot.x >= MARGIN && spot.x <= maxX && spot.y >= MARGIN && spot.y <= maxY;
  const clear = (spot: { x: number; y: number }) =>
    ![target, avoid].some(box => box && overlaps({ ...spot, ...bubble }, box));
  const spot = spots.find(item => inside(item) && clear(item));
  return (
    spot ?? {
      x: clamp(target.x + target.width - bubble.width - GAP, maxX),
      y: clamp(target.y + target.height - bubble.height - GAP, maxY)
    }
  );
}
