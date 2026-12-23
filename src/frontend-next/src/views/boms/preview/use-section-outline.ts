import { ref } from 'vue';
import type { Ref } from 'vue';

export const sectionAnchor = (index: number) => `bom-section-${index + 1}`;

/** 左侧目录与正文滚动位置的联动 */
export function useSectionOutline(documentScroller: Ref<HTMLElement | null>, count: Ref<number>) {
  const activeSectionIndex = ref(0);

  const element = (index: number) => documentScroller.value?.querySelector(`#${sectionAnchor(index)}`);

  function scrollToSection(index: number) {
    const container = documentScroller.value;
    const target = element(index);
    if (!container || !target) return;
    activeSectionIndex.value = index;
    const offset = target.getBoundingClientRect().top - container.getBoundingClientRect().top;
    container.scrollTo({ top: container.scrollTop + offset - 12, behavior: 'smooth' });
  }

  function updateActiveSection() {
    const container = documentScroller.value;
    if (!container) return;
    // 最后一区可能不够高，滚到底时直接选中它
    if (container.scrollTop > 0 && container.scrollTop + container.clientHeight >= container.scrollHeight - 2) {
      activeSectionIndex.value = count.value - 1;
      return;
    }
    const top = container.getBoundingClientRect().top + 40;
    const index = Array.from({ length: count.value }).findIndex(
      (_, position) => (element(position)?.getBoundingClientRect().bottom ?? 0) > top
    );
    if (index >= 0) activeSectionIndex.value = index;
  }

  return { activeSectionIndex, scrollToSection, updateActiveSection };
}
