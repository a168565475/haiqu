import { computed, onBeforeUnmount, ref, watch } from 'vue';
import type { Ref } from 'vue';
import { fetchMaterialCatalog, materialCatalogError } from '@/api/materialCatalog';
import type { BomLineInput } from '@/types/bom';

export type SprayState = 'on' | 'off' | 'loading' | 'error' | 'archived';

/** 五金品名是否开启喷塑：同一品名只读一次，维护配置后重新读取 */
export function useHardwareSpray(lines: Ref<BomLineInput[]>, refreshKey: Ref<number>) {
  const catalogIds = computed(() => {
    const ids = lines.value.filter(line => !line.material_catalog_archived).map(line => line.material_catalog_id);
    return [...new Set(ids.filter((id): id is string => Boolean(id)))].sort();
  });
  const enabled = ref<Record<string, boolean>>({});
  const errors = ref<Record<string, string>>({});
  let latest = 0;

  async function loadOne(id: string, request: number) {
    try {
      const { data } = await fetchMaterialCatalog(id);
      if (request !== latest) return;
      if (data.id !== id || data.category_key !== 'HARDWARE' || typeof data.spray_enabled !== 'boolean') {
        throw new Error('五金品名的喷塑配置不匹配，请重新读取。');
      }
      enabled.value[id] = data.spray_enabled;
    } catch (error) {
      if (request === latest) errors.value[id] = materialCatalogError(error);
    }
  }

  async function loadSpray() {
    latest += 1;
    const request = latest;
    enabled.value = {};
    errors.value = {};
    await Promise.all(catalogIds.value.map(id => loadOne(id, request)));
  }

  function sprayState(line: BomLineInput): SprayState {
    if (line.material_catalog_archived) return 'archived';
    // 没有关联档案的旧明细一直可以选颜色
    if (!line.material_catalog_id) return 'on';
    if (errors.value[line.material_catalog_id]) return 'error';
    const value = enabled.value[line.material_catalog_id];
    if (value === undefined) return 'loading';
    return value ? 'on' : 'off';
  }

  const sprayError = (line: BomLineInput) => errors.value[line.material_catalog_id || ''] || '';

  watch([() => catalogIds.value.join('|'), refreshKey], loadSpray, { immediate: true });
  onBeforeUnmount(() => {
    latest += 1;
  });

  return { sprayState, sprayError, loadSpray };
}
