import { ref } from 'vue';
import { manualOptions } from '@/api/financeManualPayables';
import type { ManualPayableOptions } from '@/types/financeManualPayables';
import { loadMessage } from '../request-error';

/** 登记窗口里可选的材料商和加工厂 */
export function usePartyOptions() {
  const options = ref<ManualPayableOptions>({ suppliers: [], factories: [] });
  const loadingOptions = ref(false);
  const optionsError = ref('');

  async function loadOptions() {
    loadingOptions.value = true;
    optionsError.value = '';
    try {
      options.value = await manualOptions();
    } catch (cause) {
      optionsError.value = loadMessage(cause, '加载往来单位失败。');
    } finally {
      loadingOptions.value = false;
    }
  }

  return { options, loadingOptions, optionsError, loadOptions };
}
