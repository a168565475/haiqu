import { onBeforeUnmount, ref } from 'vue';
import { fetchMaterialTrackingDetail } from '@/api/materialTracking';
import { workbenchErrorMessage } from '@/utils/workbench';
import type { MaterialTrackingDetail, MaterialTrackingRow } from '@/types/materialTracking';
import type { DetailSection } from './tracking-stages';

export interface SelectedStage {
  row: MaterialTrackingRow;
  section: DetailSection;
}

/** 点开某个环节时读取该任务的批次明细；换一格或重新查询时丢弃上一次的结果 */
export function useTrackingDetail() {
  const selected = ref<SelectedStage | null>(null);
  const detail = ref<MaterialTrackingDetail | null>(null);
  const detailError = ref('');
  let detailRequest: AbortController | undefined;

  function resetDetail() {
    detailRequest?.abort();
    selected.value = null;
    detail.value = null;
    detailError.value = '';
  }

  async function openDetail(row: MaterialTrackingRow, section: DetailSection) {
    resetDetail();
    const request = new AbortController();
    detailRequest = request;
    selected.value = { row, section };
    try {
      const data = await fetchMaterialTrackingDetail(row.id, request.signal);
      if (!request.signal.aborted) detail.value = data;
    } catch (error) {
      if (!request.signal.aborted) detailError.value = workbenchErrorMessage(error, '加载材料跟踪明细');
    }
  }

  onBeforeUnmount(() => detailRequest?.abort());

  return { selected, detail, detailError, openDetail, resetDetail };
}
