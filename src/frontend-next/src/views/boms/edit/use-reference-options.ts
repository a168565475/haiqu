import { ref } from 'vue';
import { ElMessage } from 'element-plus';
import { fetchBomEditorReferenceOptions } from '@/api/boms';
import { fetchAllProductionDataRecords } from '@/api/productionData';
import type { BomEditorReferenceOptions } from '@/types/bom';
import type { TubeCoatingColor } from '@/types/productionData';
import { apiError } from './bom-request';

/** 生产维护选项和喷塑颜色：用到时才读取，同时只发一次请求 */
export function useReferenceOptions() {
  const editorReferenceOptions = ref<BomEditorReferenceOptions | null>(null);
  const editorReferenceOptionsLoading = ref(false);
  const editorReferenceOptionsError = ref('');
  let editorReferenceOptionsPromise: Promise<BomEditorReferenceOptions | null> | null = null;
  const tubeOptionsLoading = ref(false);
  const tubeCoatingColors = ref<TubeCoatingColor[]>([]);

  async function ensureEditorReferenceOptions() {
    if (editorReferenceOptions.value) return editorReferenceOptions.value;
    if (editorReferenceOptionsPromise) return editorReferenceOptionsPromise;
    editorReferenceOptionsLoading.value = true;
    editorReferenceOptionsError.value = '';
    editorReferenceOptionsPromise = fetchBomEditorReferenceOptions()
      .then(options => {
        editorReferenceOptions.value = options;
        return options;
      })
      .catch(error => {
        editorReferenceOptionsError.value = apiError(error, '生产维护选项加载失败，请稍后重试。');
        ElMessage.error(editorReferenceOptionsError.value);
        return null;
      })
      .finally(() => {
        editorReferenceOptionsLoading.value = false;
        editorReferenceOptionsPromise = null;
      });
    return editorReferenceOptionsPromise;
  }

  async function loadCoatingColors() {
    tubeOptionsLoading.value = true;
    try {
      tubeCoatingColors.value = await fetchAllProductionDataRecords<TubeCoatingColor>('tube-coating-colors');
    } catch {
      ElMessage.warning('喷塑颜色加载失败，请检查后端服务后刷新页面。');
    } finally {
      tubeOptionsLoading.value = false;
    }
  }

  return {
    editorReferenceOptions,
    editorReferenceOptionsLoading,
    editorReferenceOptionsError,
    tubeOptionsLoading,
    tubeCoatingColors,
    ensureEditorReferenceOptions,
    loadCoatingColors
  };
}

export type ReferenceOptions = ReturnType<typeof useReferenceOptions>;
