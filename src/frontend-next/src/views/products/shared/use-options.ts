import { ref } from 'vue';
import type { Ref } from 'vue';
import { fieldErrorMessage } from './field-error';

/** 筛选用的选项；读不到时列表照常使用 */
export function useOptions<Options>(empty: Options, fetchOptions: () => Promise<Options>, failed: string) {
  const options = ref(empty) as Ref<Options>;
  const optionsLoading = ref(false);
  const optionsError = ref('');

  async function loadOptions() {
    optionsLoading.value = true;
    optionsError.value = '';
    try {
      options.value = await fetchOptions();
    } catch (error) {
      optionsError.value = fieldErrorMessage(error, failed);
    } finally {
      optionsLoading.value = false;
    }
  }

  return { options, optionsLoading, optionsError, loadOptions };
}
