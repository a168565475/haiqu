import { ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { fetchBomPurchaseProblems } from '@/api/boms';
import type { BomDocument } from './use-bom-document';
import type { LineProblems } from './use-line-problems';

/** 打开时：从采购页点过来的直接定位到那一行；早先确认的 BOM 有采购用不了的行，在顶部提示 */
export function useConfirmedProblems({ bom, sections }: BomDocument, { reveal }: LineProblems) {
  const route = useRoute();
  const purchaseProblems = ref<string[]>([]);
  let openedLine = '';

  function openLinkedLine() {
    const lineId = String(route.query?.line ?? '');
    if (!lineId || openedLine === lineId) return;
    openedLine = lineId;
    const sectionIndex = sections.value.findIndex(section => section.lines.some(line => line.id === lineId));
    const lineIndex = sections.value[sectionIndex]?.lines.findIndex(line => line.id === lineId) ?? -1;
    reveal({ sectionIndex, lineIndex });
  }

  watch(bom, async current => {
    purchaseProblems.value = [];
    if (!current) return;
    openLinkedLine();
    if (current.status !== 'VERIFIED') return;
    try {
      const found = await fetchBomPurchaseProblems([current.id]);
      if (bom.value === current) purchaseProblems.value = found[current.id] ?? [];
    } catch {
      // 只是提示，读不到不影响编辑；采购页仍会逐行说明原因
    }
  });

  return { purchaseProblems };
}
