/** 分色填写点开后的浮层。每一区各有一个，按钮只在展开时指向自己的那个 */
export const openedColors = (area: string) =>
  document
    .getElementById(document.querySelector(`${area} .color-count-trigger`)?.getAttribute('aria-describedby') ?? '')
    ?.querySelector('.color-quantities');

/** 浮层点外面才收起 */
export function closeOpenedColors(area: string) {
  if (openedColors(area)) document.querySelector<HTMLElement>(`${area} .color-count-trigger`)?.click();
}
