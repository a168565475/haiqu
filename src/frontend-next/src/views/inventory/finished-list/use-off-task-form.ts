import { computed, onBeforeUnmount, ref } from 'vue';
import { ElMessage } from 'element-plus';
import { isAxiosError } from 'axios';
import { fetchInventoryOptions } from '@/api/inventory';
import { fetchOffTaskOptions, submitOffTaskReceipts } from '@/api/offTaskReceipts';
import { apiErrorMessage } from '@/utils/api-error';
import { createClientUuid } from '@/utils/clientUuid';
import type { OffTaskOptions, OffTaskProduct } from '@/types/offTaskReceipts';

export interface OffTaskRow {
  key: number;
  orderNumber: string;
  name: string;
  specification: string;
  color: string;
  unitId: string;
  quantity: string;
  perBox: string;
  locationId: string;
  /** 从产品档案里选的那个；手填的没有 */
  product?: OffTaskProduct;
}
export type OffTaskField = Exclude<keyof OffTaskRow, 'key' | 'product'>;
export interface PlaceOption {
  id: string;
  label: string;
}

const MAX_ROWS = 100;
const today = () => new Date().toLocaleDateString('sv-SE');
const positive = (value: string) => /^\d+$/.test(value) && Number.isSafeInteger(Number(value)) && Number(value) > 0;

const checks: { field: OffTaskField; wrong: (row: OffTaskRow) => boolean; text: string }[] = [
  { field: 'orderNumber', wrong: row => !row.orderNumber.trim(), text: '请填原单号' },
  { field: 'name', wrong: row => !row.name.trim(), text: '请填产品' },
  { field: 'unitId', wrong: row => !row.unitId, text: '请选单位' },
  { field: 'quantity', wrong: row => !positive(row.quantity.trim()), text: '入库数量要填正整数' },
  {
    field: 'perBox',
    wrong: row => Boolean(row.perBox.trim()) && !positive(row.perBox.trim()),
    text: '每箱数量要填正整数，或者留空'
  },
  { field: 'locationId', wrong: row => !row.locationId, text: '请选库位' }
];

/** 只带着原单号的空行不算填过 */
const filled = (row: OffTaskRow) =>
  Boolean(
    row.name.trim() || row.specification.trim() || row.color.trim() || row.quantity.trim() || row.perBox.trim()
  ) || Boolean(row.locationId);

/** 不在生产任务单里的成品：一行一个产品，一次可以填几张原单 */
export function useOffTaskForm() {
  const visible = ref(false);
  const loading = ref(false);
  const saving = ref(false);
  const error = ref('');
  const date = ref(today());
  const rows = ref<OffTaskRow[]>([]);
  const options = ref<OffTaskOptions>({ products: [], units: [] });
  const places = ref<PlaceOption[]>([]);
  /** 点过确认之后才标出没填对的格子 */
  const checked = ref(false);
  let requestId = '';
  let nextKey = 0;
  let latest = 0;

  const usedRows = computed(() => rows.value.filter(filled));
  const dirty = computed(() => rows.value.some(row => filled(row) || Boolean(row.orderNumber.trim())));
  const isWrong = (row: OffTaskRow, field: OffTaskField) =>
    checked.value && filled(row) && checks.some(check => check.field === field && check.wrong(row));

  function addRow() {
    if (rows.value.length >= MAX_ROWS) {
      ElMessage.warning(`一次最多填 ${MAX_ROWS} 行，请先入库再继续填。`);
      return;
    }
    nextKey += 1;
    rows.value.push({
      key: nextKey,
      orderNumber: rows.value.at(-1)?.orderNumber ?? '',
      name: '',
      specification: '',
      color: '',
      unitId: '',
      quantity: '',
      perBox: '',
      locationId: ''
    });
  }
  function removeRow(row: OffTaskRow) {
    rows.value = rows.value.filter(item => item.key !== row.key);
    if (!rows.value.length) addRow();
  }
  function chooseProduct(row: OffTaskRow, product: OffTaskProduct) {
    Object.assign(row, {
      product,
      name: product.name,
      specification: product.specification,
      color: product.colors.length === 1 ? product.colors[0] : '',
      unitId: product.unit_id ?? row.unitId
    });
  }

  async function load() {
    latest += 1;
    const current = latest;
    loading.value = true;
    error.value = '';
    try {
      const [choices, stock] = await Promise.all([fetchOffTaskOptions(), fetchInventoryOptions()]);
      if (current !== latest) return;
      options.value = choices;
      const active = stock.locations.filter(item => item.status === 'ACTIVE');
      // 只有一个库区时，库位号就说得清
      const single = new Set(active.map(item => item.zone)).size <= 1;
      const zoneNames = new Map(stock.zones.map(zone => [zone.id, zone.zone_name]));
      places.value = active.map(item => ({
        id: item.id,
        label: single ? item.location_number : `${zoneNames.get(item.zone) ?? ''} ${item.location_number}`
      }));
    } catch (cause) {
      if (current === latest) error.value = apiErrorMessage(cause, { fallback: '产品和库位读取失败，请重试。' });
    } finally {
      if (current === latest) loading.value = false;
    }
  }

  function open() {
    requestId = createClientUuid();
    rows.value = [];
    checked.value = false;
    date.value = today();
    addRow();
    visible.value = true;
    load();
  }

  function problem() {
    if (!date.value) return '请选择入库日期。';
    if (!usedRows.value.length) return '请至少填一行。';
    for (const row of usedRows.value) {
      const failed = checks.find(check => check.wrong(row));
      if (failed) return `第 ${rows.value.indexOf(row) + 1} 行：${failed.text}。`;
    }
    return '';
  }

  const payload = () => ({
    request_id: requestId,
    receipt_date: date.value,
    lines: usedRows.value.map(row => ({
      order_number: row.orderNumber.trim(),
      // 选了产品又改了名字，就不再算档案里的那个
      product_catalog_id: row.product && row.product.name === row.name.trim() ? row.product.id : null,
      product_name: row.name.trim(),
      specification: row.specification.trim(),
      actual_color: row.color.trim(),
      unit_id: row.unitId,
      received_quantity: Number(row.quantity.trim()),
      quantity_per_box: row.perBox.trim() ? Number(row.perBox.trim()) : null,
      location_id: row.locationId
    }))
  });

  /** 入库成功返回 true */
  async function submit() {
    if (saving.value || loading.value) return false;
    checked.value = true;
    const text = problem();
    if (text) {
      ElMessage.warning(text);
      return false;
    }
    saving.value = true;
    error.value = '';
    try {
      const items = await submitOffTaskReceipts(payload());
      ElMessage.success(`已入库 ${items.length} 行。`);
      visible.value = false;
      return true;
    } catch (cause) {
      // 没收到结果时编号不变，原样再点一次最多只入一次
      error.value =
        isAxiosError(cause) && !cause.response
          ? '没有收到入库结果，可能已经入库了。请不要改内容，直接再点一次“确认入库”，不会重复入库。'
          : apiErrorMessage(cause, { fallback: '入库失败，请重试。' });
      return false;
    } finally {
      saving.value = false;
    }
  }

  onBeforeUnmount(() => {
    latest += 1;
  });

  return {
    visible,
    loading,
    saving,
    error,
    date,
    rows,
    options,
    places,
    usedRows,
    dirty,
    isWrong,
    addRow,
    removeRow,
    chooseProduct,
    load,
    open,
    submit
  };
}
