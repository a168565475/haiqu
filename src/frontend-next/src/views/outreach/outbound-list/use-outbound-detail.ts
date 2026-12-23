import { ref } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { cancelOutboundMessage, fetchOutboundMessage, outreachErrorMessage } from '@/api/outreach';
import type { OutboundMessage, OutboundMessageDetail } from '@/types/outreach';

/** 一封信的详情和取消发送；连续打开几封时只显示最后点的那封 */
export function useOutboundDetail(refresh: () => void) {
  const detailVisible = ref(false);
  const detailLoading = ref(false);
  const detail = ref<OutboundMessageDetail | null>(null);
  const detailEtag = ref<string | null>(null);
  const cancelling = ref(false);
  const cancelError = ref('');
  let latest = 0;

  async function openDetail(row: Pick<OutboundMessage, 'id'>) {
    latest += 1;
    const request = latest;
    detailVisible.value = true;
    detailLoading.value = true;
    detail.value = null;
    cancelError.value = '';
    try {
      const result = await fetchOutboundMessage(row.id);
      if (request !== latest) return;
      detail.value = result.data;
      detailEtag.value = result.etag;
    } catch (error) {
      if (request !== latest) return;
      ElMessage.error(outreachErrorMessage(error));
      detailVisible.value = false;
    } finally {
      if (request === latest) detailLoading.value = false;
    }
  }

  async function cancelCurrent() {
    const current = detail.value;
    if (!current || !detailEtag.value) return;
    try {
      await ElMessageBox.confirm(`取消发给 ${current.to_address} 的这封信？取消后不会再发送。`, '取消发送', {
        confirmButtonText: '取消发送',
        cancelButtonText: '再想想',
        type: 'warning'
      });
    } catch {
      return;
    }
    const request = latest;
    cancelling.value = true;
    cancelError.value = '';
    try {
      const result = await cancelOutboundMessage(current.id, detailEtag.value);
      if (request === latest) {
        detail.value = result.data;
        detailEtag.value = result.etag;
      }
      ElMessage.success('已取消');
      refresh();
    } catch (error) {
      cancelError.value = outreachErrorMessage(error);
    } finally {
      cancelling.value = false;
    }
  }

  return { detailVisible, detailLoading, detail, cancelling, cancelError, openDetail, cancelCurrent };
}
