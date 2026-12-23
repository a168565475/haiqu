import { ref } from 'vue';
import type { Ref } from 'vue';
import { ElMessage } from 'element-plus';
import { isAxiosError, isCancel } from 'axios';
import { fetchInboundMaterial, fetchInboundMaterials } from '@/api/inventoryMaterialSources';
import { apiErrorMessage } from '@/utils/api-error';
import { catalogOwnOptions } from '@/components/products/materialSelection';
import type { MaterialReceivingOptions } from '@/types/inventory';
import type { MaterialCatalog, MaterialCatalogSummary } from '@/types/materialCatalog';
import type { SampleMaterialCategory } from '@/types/sampleMaterial';
import { CATEGORY_TO_CATALOG, setSingleValues } from './transfer-row';
import type { CatalogCategory, TransferRow } from './transfer-row';

export const SAVE_FAILED = '材料收发保存失败，请修改后重试。';
const LOAD_FAILED = '材料资料加载失败，请刷新重试。';

interface CatalogContext {
  rows: Ref<TransferRow[]>;
  options: Ref<MaterialReceivingOptions>;
  categories: Ref<CatalogCategory[]>;
}

const blankContent = () => ({
  attributes: {},
  color: {},
  unitId: '',
  warehouseId: '',
  zoneId: '',
  quantity: '',
  rawLength: ''
});

/** 各分区的品名清单和品名资料。整页重读后，之前没回来的请求一律作废 */
export function useTransferCatalogs({ rows, options, categories }: CatalogContext) {
  const catalogs = ref<Record<string, MaterialCatalogSummary[]>>({});
  const categoryLoading = ref<Record<string, boolean>>({});
  const details = new Map<string, MaterialCatalog>();
  const requests = new Map<string, Promise<void>>();
  let sourceVersion = 0;

  const zonesFor = (row: TransferRow) => options.value.zones.filter(zone => zone.warehouse === row.warehouseId);

  /** 只有一个库区时直接带出 */
  function settleZone(row: TransferRow) {
    const zones = zonesFor(row);
    row.zoneId = zones.length === 1 ? zones[0].id : '';
  }

  /** 每页 100 条，按总页数读完；中途整页重读则停下 */
  async function fetchPages(category: string, version: number, page = 1): Promise<MaterialCatalogSummary[]> {
    const response = await fetchInboundMaterials({ category, page, page_size: 100 });
    if (version !== sourceVersion || page >= response.meta.total_pages) return response.data;
    return [...response.data, ...(await fetchPages(category, version, page + 1))];
  }

  async function requestCategory(key: string) {
    const version = sourceVersion;
    categoryLoading.value[key] = true;
    try {
      const items = await fetchPages(key, version);
      if (version === sourceVersion) catalogs.value[key] = items;
    } catch (error) {
      if (version === sourceVersion && !isCancel(error)) {
        ElMessage.error(apiErrorMessage(error, { fallback: LOAD_FAILED }));
      }
    } finally {
      if (version === sourceVersion) {
        categoryLoading.value[key] = false;
        requests.delete(key);
      }
    }
  }

  function loadCategory(category: SampleMaterialCategory): Promise<void> {
    const key = CATEGORY_TO_CATALOG[category];
    if (catalogs.value[key]) return Promise.resolve();
    const running = requests.get(key);
    if (running) return running;
    const request = requestCategory(key);
    requests.set(key, request);
    return request;
  }

  /** 品名有默认仓就用默认仓；刷新时只在默认仓变了的情况下改动 */
  function applyBaseWarehouse(row: TransferRow, previousBase: string | null | undefined, preserve: boolean) {
    const suggested = row.catalog?.base_warehouse_id || '';
    const available = options.value.warehouses.some(warehouse => warehouse.id === suggested);
    const settled = preserve && suggested === previousBase && row.warehouseId === suggested && available;
    if (suggested && !settled) {
      row.warehouseId = available ? suggested : '';
      settleZone(row);
    } else if (preserve && previousBase && !suggested) {
      row.warehouseId = '';
      row.zoneId = '';
    }
  }

  async function loadRowMaterial(row: TransferRow, value: string, preserve = false) {
    const { category, selectionVersion } = row;
    const version = selectionVersion + 1;
    const generation = sourceVersion;
    const previousBase = row.catalog?.base_warehouse_id;
    Object.assign(row, {
      selectionVersion: version,
      catalogId: value,
      catalog: undefined,
      selectionOptions: undefined,
      selectionError: '',
      selectionLoading: Boolean(value),
      ...(preserve ? {} : blankContent())
    });
    if (!value) return;
    const current = () =>
      generation === sourceVersion && row.selectionVersion === version && rows.value.some(item => item.key === row.key);
    try {
      const catalog = details.get(value) ?? (await fetchInboundMaterial(value)).data;
      if (!current()) return;
      if (catalog.id !== value || catalog.category_key !== CATEGORY_TO_CATALOG[category]) {
        throw new Error('品名与当前分区不一致，请重选');
      }
      details.set(value, catalog);
      row.catalog = catalog;
      row.selectionOptions = catalogOwnOptions(catalog, 'BASE');
      if (!preserve) setSingleValues(row, categories.value);
      applyBaseWarehouse(row, previousBase, preserve);
    } catch (error) {
      if (!current() || isCancel(error)) return;
      const own = error instanceof Error && !isAxiosError(error);
      row.selectionError = own ? error.message : apiErrorMessage(error, { fallback: LOAD_FAILED });
      ElMessage.error(row.selectionError);
    } finally {
      if (current()) row.selectionLoading = false;
    }
  }

  /** 作废所有在途请求并清空缓存 */
  function resetCatalogs() {
    sourceVersion += 1;
    requests.clear();
    details.clear();
    catalogs.value = {};
    categoryLoading.value = {};
    rows.value.forEach(row => {
      row.selectionVersion += 1;
    });
  }

  /** 保存后品名资料可能有新版本，下次选用时重新读取 */
  const forgetMaterial = (id: string) => details.delete(id);

  return {
    catalogs,
    categoryLoading,
    zonesFor,
    settleZone,
    loadCategory,
    loadRowMaterial,
    resetCatalogs,
    forgetMaterial
  };
}
