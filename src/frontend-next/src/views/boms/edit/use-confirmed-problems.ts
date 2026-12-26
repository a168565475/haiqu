import { computed, ref, watch } from 'vue';
import { useRoute } from 'vue-router';
import { fetchBomPurchaseFlags } from '@/api/bomPurchasing';
import { fetchBomPurchaseProblems } from '@/api/boms';
import type { BomLineInput } from '@/types/bom';
import type { BomPurchaseFlag } from '@/types/bomPurchasing';
import type { BomDocument } from './use-bom-document';
import type { LineProblems } from './use-line-problems';

/** 打开时：从采购页点过来的直接定位到那一行；早先确认的 BOM 有采购用不了的行、采购标了有问题的行，在顶部提示 */
export function useConfirmedProblems({ bom, sections }: BomDocument, { reveal, showServerProblems }: LineProblems) {
  const route = useRoute();
  const purchaseProblems = ref<string[]>([]);
  const purchaseFlags = ref<BomPurchaseFlag[]>([]);
  /** 顶部那一句提示；两种都有就写在一起 */
  const purchaseNotice = computed(() => {
    const parts = [
      purchaseProblems.value.length ? `有 ${purchaseProblems.value.length} 行采购用不了` : '',
      purchaseFlags.value.length ? `采购标了 ${purchaseFlags.value.length} 行有问题` : ''
    ].filter(Boolean);
    return parts.length ? `这张 BOM ${parts.join('，')}，改好后重新确认。` : '';
  });

  const showPurchaseNotice = () =>
    showServerProblems([...purchaseProblems.value, ...purchaseFlags.value.map(flag => flag.message)], '采购反映的问题');

  /** 这一行采购说了什么；没有就是空 */
  const flagText = (line: BomLineInput) =>
    purchaseFlags.value
      .filter(flag => flag.bom_line_id === line.id)
      .map(flag => flag.message.slice(flag.message.indexOf('：') + 1))
      .join('；');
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
    purchaseFlags.value = [];
    if (!current) return;
    openLinkedLine();
    // 只是提示，读不到不影响编辑；采购页仍会逐行说明原因
    const [problems, flags] = await Promise.all([
      current.status === 'VERIFIED' ? fetchBomPurchaseProblems([current.id]).catch(() => ({})) : {},
      fetchBomPurchaseFlags([current.id]).catch(() => ({}))
    ]);
    if (bom.value !== current) return;
    purchaseProblems.value = (problems as Record<string, string[]>)[current.id] ?? [];
    purchaseFlags.value = (flags as Record<string, BomPurchaseFlag[]>)[current.id] ?? [];
  });

  return { purchaseNotice, showPurchaseNotice, flagText };
}
