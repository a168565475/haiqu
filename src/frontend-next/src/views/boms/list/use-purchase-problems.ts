import { ref, watch } from 'vue';
import type { Ref } from 'vue';
import { fetchBomPurchaseFlags } from '@/api/bomPurchasing';
import { fetchBomPurchaseProblems } from '@/api/boms';
import type { Bom } from '@/types/bom';
import type { BomPurchaseFlag } from '@/types/bomPurchasing';

/** 列表显示后再查：已确认的 BOM 有没有采购用不了的行，和采购标了有问题的行。不拖慢列表；查不到只是不显示 */
export function usePurchaseProblems(rows: Ref<Bom[]>) {
  const problems = ref<Record<string, string[]>>({});
  const flags = ref<Record<string, BomPurchaseFlag[]>>({});

  watch(rows, async current => {
    problems.value = {};
    flags.value = {};
    const confirmed = current.filter(row => row.status === 'VERIFIED').map(row => row.id);
    const [unusable, flagged] = await Promise.all([
      confirmed.length ? fetchBomPurchaseProblems(confirmed).catch(() => ({})) : {},
      current.length ? fetchBomPurchaseFlags(current.map(row => row.id)).catch(() => ({})) : {}
    ]);
    if (rows.value !== current) return;
    problems.value = unusable;
    flags.value = flagged;
  });

  /** 放在确认状态下面那一行：“2 行采购用不了，采购标了 1 行” */
  function noticeOf(bom: Bom) {
    const unusable = problems.value[bom.id] ?? [];
    const flagged = flags.value[bom.id] ?? [];
    const text = [
      unusable.length ? `${unusable.length} 行采购用不了` : '',
      flagged.length ? `采购标了 ${flagged.length} 行` : ''
    ];
    return {
      text: text.filter(Boolean).join('，'),
      detail: [...unusable, ...flagged.map(item => item.message)].join('\n'),
      lineId: flagged[0]?.bom_line_id ?? ''
    };
  }

  return { noticeOf };
}
