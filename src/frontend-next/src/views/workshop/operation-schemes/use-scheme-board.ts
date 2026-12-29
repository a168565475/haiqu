import { computed, onBeforeUnmount, ref } from 'vue';
import { fetchCraftOperations, fetchInternalCrafts } from '@/api/operationSchemes';
import { apiErrorMessage } from '@/utils/api-error';
import { sumWageAmounts } from '@/utils/wageMoney';
import { plainPrice, wageTotal } from '@/utils/wage-total';
import { useAuthStore } from '@/stores/auth';
import type { OperationPrice } from '@/types/operationScheme';
import type { Craft, Operation } from '@/types/workshopConfig';

export type SchemeOperation = Operation & OperationPrice;

export interface SchemeCard {
  name: string;
  operations: SchemeOperation[];
  /** 做一件的合计；一道都没定价时为空 */
  total: string;
  unpriced: number;
}

const operationTotal = (row: SchemeOperation) =>
  wageTotal(plainPrice(row.unit_price), String(row.times_per_product ?? 1));

/** 标签上的字：“铆交叉 0.04×3” */
export function operationLabel(row: SchemeOperation) {
  if (row.unit_price === null || row.unit_price === undefined) return row.name;
  const times = row.times_per_product ?? 1;
  return `${row.name} ${plainPrice(row.unit_price)}${times > 1 ? `×${times}` : ''}`;
}

function toCards(rows: SchemeOperation[]): SchemeCard[] {
  const groups = new Map<string, SchemeOperation[]>();
  rows.forEach(row => groups.set(row.product_name, [...(groups.get(row.product_name) ?? []), row]));
  return [...groups]
    .map(([name, operations]) => {
      const totals = operations.map(operationTotal).filter(Boolean);
      return {
        name,
        operations,
        total: totals.length ? sumWageAmounts(totals) : '',
        unpriced: operations.length - totals.length
      };
    })
    .sort((a, b) => a.name.localeCompare(b.name, 'zh-CN'));
}

/** 某道工艺下的全部工价方案 */
export function useSchemeBoard(fixedCraft?: string) {
  const auth = useAuthStore();
  const can = (action: 'view' | 'add' | 'change') =>
    Boolean(auth.user?.is_superuser) || auth.hasPermission(`workshop_config.${action}_operation`);
  const canView = computed(() => can('view'));
  const canEdit = computed(() => can('add') && can('change'));

  const crafts = ref<Craft[]>([]);
  const craftId = ref(fixedCraft ?? '');
  const rows = ref<SchemeOperation[]>([]);
  const keyword = ref('');
  const loading = ref(false);
  const error = ref('');
  let latest = 0;

  const craft = computed(() => crafts.value.find(item => item.id === craftId.value));
  const isTube = computed(() => craft.value?.workshop_name === '金工车间');
  const cards = computed(() => toCards(rows.value));
  const shown = computed(() => {
    const word = keyword.value.trim().toLowerCase();
    if (!word) return cards.value;
    return cards.value.filter(card =>
      [card.name, ...card.operations.map(row => row.name)].some(text => text.toLowerCase().includes(word))
    );
  });

  async function load() {
    if (!canView.value) return;
    latest += 1;
    const current = latest;
    loading.value = true;
    error.value = '';
    try {
      if (!crafts.value.length) {
        const all = await fetchInternalCrafts();
        if (current !== latest) return;
        crafts.value = all;
        craftId.value ||= all.find(item => item.active_operation_count)?.id ?? all[0]?.id ?? '';
      }
      const found = craftId.value ? await fetchCraftOperations(craftId.value) : [];
      if (current === latest) rows.value = found;
    } catch (cause) {
      if (current === latest) error.value = apiErrorMessage(cause, { fallback: '方案没有读出来，请重试。' });
    } finally {
      if (current === latest) loading.value = false;
    }
  }

  function changeCraft(id: string) {
    craftId.value = id;
    rows.value = [];
    keyword.value = '';
    return load();
  }

  onBeforeUnmount(() => {
    latest += 1;
  });

  return { canView, canEdit, crafts, craftId, craft, isTube, shown, cards, keyword, loading, error, load, changeCraft };
}
