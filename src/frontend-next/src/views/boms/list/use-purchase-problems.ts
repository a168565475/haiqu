import { ref, watch } from 'vue';
import type { Ref } from 'vue';
import { fetchBomPurchaseProblems } from '@/api/boms';
import type { Bom } from '@/types/bom';

/** 列表显示后再查已确认的 BOM 有没有采购用不了的行，不拖慢列表；查不到只是不显示 */
export function usePurchaseProblems(rows: Ref<Bom[]>) {
  const problems = ref<Record<string, string[]>>({});
  watch(rows, async current => {
    problems.value = {};
    const ids = current.filter(row => row.status === 'VERIFIED').map(row => row.id);
    if (!ids.length) return;
    try {
      const found = await fetchBomPurchaseProblems(ids);
      if (rows.value === current) problems.value = found;
    } catch {
      // 只是提示，确认和采购页仍会逐行检查
    }
  });
  return problems;
}
