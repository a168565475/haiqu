/** 预览和打印统一的分区顺序，未列出的分区排在最后 */
const sectionOrder = ['管材类', '五金件', '塑料件类', '面料类', '裁剪明细', '辅料类', '包材类'];

function rank(title: string) {
  const index = sectionOrder.indexOf(title);
  return index < 0 ? sectionOrder.length : index;
}

export function sortSections<Section extends { title: string }>(sections: Section[]): Section[] {
  return [...sections].sort((left, right) => rank(left.title) - rank(right.title));
}
