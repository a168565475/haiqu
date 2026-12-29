import { computed, ref } from 'vue';
import type { ShallowRef } from 'vue';
import type { DeliveryDetails } from '@/types/inventory';
import { hasArrivalQuantity } from './receiving-line';
import type { ReceivingLine, ReceivingRow } from './receiving-line';
import { asRecord } from './receiving-restore';

/** 按哪样来选：材料类别，或订了货还没到齐的供应商 */
export type PickBy = 'MATERIAL' | 'SUPPLIER';
export interface PickChoice {
  key: string;
  label: string;
  note: string;
}
export interface SupplierOption {
  id: string;
  name: string;
  pinyin: string;
}

/** 这家供应商在这一行订了多少、到了多少、还差多少 */
export function supplierTotalsOf(line: ReceivingLine, supplierId: string) {
  const totals = line.supplier_totals?.find(item => item.supplier_id === supplierId);
  return totals?.purchased_quantity ? totals : undefined;
}

/** 这家还没到的数量，去掉接口小数末尾的 0；没下过单或已到齐返回空 */
export function remainingOf(line: ReceivingLine, supplierId: string): string {
  const remaining = Number(supplierTotalsOf(line, supplierId)?.remaining_quantity || 0);
  if (!Number.isFinite(remaining) || remaining <= 0) return '';
  return remaining.toLocaleString('en-US', { maximumFractionDigits: 4, useGrouping: false });
}

/** 下过单的供应商，和其中还没到齐的 */
const orderedSuppliers = (line: ReceivingLine) => line.supplier_totals?.filter(item => item.purchased_quantity) ?? [];
const waitingSuppliers = (line: ReceivingLine) =>
  orderedSuppliers(line).filter(item => remainingOf(line, item.supplier_id));
export const isUnordered = (line: ReceivingLine) => !orderedSuppliers(line).length;

const sectionOf = (line: ReceivingLine) => line.material_section ?? '';

/** 没到齐的排前面，没下单的在下面，已经到齐的放最后 */
function arrivalOrder(line: ReceivingLine): number {
  if (waitingSuppliers(line).length) return 0;
  return isUnordered(line) ? 1 : 2;
}

function materialNote(lines: ReceivingLine[]): string {
  const waiting = lines.filter(line => waitingSuppliers(line).length).length;
  const unordered = lines.filter(isUnordered).length;
  const parts = [waiting && `待收 ${waiting}`, unordered && `没下单 ${unordered}`].filter(Boolean);
  return parts.join(' · ') || '已到齐';
}

/** 这次到的是什么材料，或是哪几家送的货；选了才列物料 */
export function useReceivingPick(details: Readonly<ShallowRef<DeliveryDetails | undefined>>) {
  const by = ref<PickBy>('MATERIAL');
  const picked = ref<string[]>([]);
  const panelOpen = ref(false);

  const lines = computed<ReceivingLine[]>(() => details.value?.lines ?? []);
  const suppliers = computed(() => details.value?.suppliers ?? []);
  const pending = computed(() => details.value?.pending_suppliers ?? []);

  const choices = computed<Record<PickBy, PickChoice[]>>(() => ({
    MATERIAL: [...new Set(lines.value.map(sectionOf))].map(key => {
      const own = lines.value.filter(line => sectionOf(line) === key);
      return { key, label: own[0]?.material_section_display || '其他', note: materialNote(own) };
    }),
    SUPPLIER: pending.value.map(item => ({
      key: item.id,
      label: item.supplier_name,
      note: `待收 ${lines.value.filter(line => remainingOf(line, item.id)).length}`
    }))
  }));

  /** 选中的那些，按还没到、没下单、已到齐排好 */
  const pickedLines = computed(() => {
    const keys = new Set(picked.value);
    const chosen =
      by.value === 'MATERIAL'
        ? lines.value.filter(line => keys.has(sectionOf(line)))
        : lines.value.filter(line => waitingSuppliers(line).some(item => keys.has(item.supplier_id)));
    return [...chosen].sort((left, right) => arrivalOrder(left) - arrivalOrder(right));
  });

  /** 一行能选的供应商：下过单的、以前供过这样料的、同一类的其他家 */
  function supplierGroups(line: ReceivingLine): { label: string; options: SupplierOption[] }[] {
    const category = line.suggested_supplier_category;
    const known = new Map(suppliers.value.map(item => [item.id, item]));
    const option = (id: string, name: string): SupplierOption => ({
      id,
      name,
      pinyin: known.get(id)?.pinyin_search ?? ''
    });
    const ordered = orderedSuppliers(line).map(item => option(item.supplier_id, item.supplier_name));
    const usable = suppliers.value.filter(
      item => (!category || item.supplier_categories.includes(category)) && !ordered.some(({ id }) => id === item.id)
    );
    const before = (line.known_supplier_ids ?? [])
      .flatMap(id => usable.filter(item => item.id === id))
      .map(item => option(item.id, item.supplier_name));
    const others = usable
      .filter(item => !before.some(({ id }) => id === item.id))
      .map(item => option(item.id, item.supplier_name));
    return [
      { label: '下过采购单', options: ordered },
      { label: '以前供过这样料', options: before },
      { label: '其他供应商', options: others }
    ].filter(group => group.options.length);
  }
  const canSupply = (line: ReceivingLine, supplierId: string) =>
    supplierGroups(line).some(group => group.options.some(item => item.id === supplierId));

  /** 采购单上只有一家时不用再选；按供应商选的，就是选中的那家 */
  function defaultSupplier(line: ReceivingLine): string {
    const waiting = waitingSuppliers(line);
    const candidates =
      by.value === 'SUPPLIER' ? waiting.filter(item => picked.value.includes(item.supplier_id)) : waiting;
    const from = candidates.length ? candidates : orderedSuppliers(line);
    return from.length === 1 ? from[0]!.supplier_id : '';
  }

  function choose(nextBy: PickBy, keys: string[]) {
    by.value = nextBy;
    picked.value = keys;
    panelOpen.value = false;
  }

  /** 草稿里上次选的；早先的草稿没有记，就按填过数量的物料推出来 */
  function restore(draft: Record<string, unknown>) {
    const saved = asRecord(draft.rows);
    by.value = draft.pickBy === 'SUPPLIER' ? 'SUPPLIER' : 'MATERIAL';
    picked.value = Array.isArray(draft.picked)
      ? draft.picked.map(String)
      : lines.value
          .filter(line =>
            hasArrivalQuantity({ receivedQuantity: String(asRecord(saved[line.id]).receivedQuantity ?? '') })
          )
          .map(sectionOf);
  }

  /** 明细读回来后核对：选过的已经没有了就去掉；一样都没选时打开面板，只有一类材料就不用选 */
  function settle() {
    const available = new Set(choices.value[by.value].map(item => item.key));
    picked.value = [...new Set(picked.value)].filter(key => available.has(key));
    if (picked.value.length) return;
    const materials = choices.value.MATERIAL;
    if (materials.length === 1) choose('MATERIAL', [materials[0]!.key]);
    else panelOpen.value = materials.length > 0;
  }

  /** 没下单的那几行，用来一次选好供应商 */
  const unorderedRows = (rows: ReceivingRow[]) => rows.filter(row => isUnordered(row.line));

  const draft = () => ({ pickBy: by.value, picked: picked.value });

  return {
    by,
    picked,
    panelOpen,
    choices,
    pickedLines,
    supplierGroups,
    canSupply,
    defaultSupplier,
    unorderedRows,
    choose,
    restore,
    settle,
    draft
  };
}
