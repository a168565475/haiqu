import { computed, ref } from 'vue';
import {
  formatOutsourcingMoney,
  outsourcingLineAmount,
  outsourcingLineArea,
  sumOutsourcingAmounts,
  sumOutsourcingAreas
} from '@/utils/outsourcingPrices';
import {
  allocateTubeQuantity,
  distinctPowderText,
  groupPowderLines,
  powderPurchaseReference,
  sumPowderCounts
} from '@/utils/powderGroups';
import type { OutsourcingPriceUnit } from '@/types/tubeOutsourcing';
import { cellText, numberText } from './plan-text';
import type { EditorGroup, PlanEntry } from './plan-types';
import type { FormState } from './use-form-state';
import type { PlanLines } from './use-plan-lines';

interface PowderItem {
  group: EditorGroup;
  row: PlanEntry;
}

/** 喷塑几款一起外发时，同一种管材并成一行填合计，再按各款需求分配 */
export function usePowderLines(state: FormState, lines: PlanLines) {
  const { editorGroups, lineDate, changeQuantity, selectPartFactory } = lines;
  const showPowderProducts = ref(false);

  function summarize(items: PowderItem[]) {
    const rows = items.map(item => item.row);
    const entered = rows.filter(row => row.quantity.trim());
    const areas = entered.map(row => outsourcingLineArea(row.quantity, row.unit_area_sqm));
    const amounts = entered.map(row =>
      outsourcingLineAmount(row.quantity, row.unitPrice, row.priceUnit, row.unit_area_sqm)
    );
    return {
      items,
      rows,
      first: items[0]!,
      purchase: powderPurchaseReference(rows),
      area: entered.length ? sumOutsourcingAreas(areas) : null,
      amount: entered.length ? sumOutsourcingAmounts(amounts) : null,
      total: rows.reduce((sum, row) => sum + Number(row.quantity || 0), 0)
    };
  }

  const powderGroups = computed(() => {
    const items = editorGroups.value.flatMap(group => group.rows.map(row => ({ group, row })));
    return groupPowderLines(items, ({ group, row }) => ({
      powder_stock_key: group.loadError || !group.context?.ready || row.blockers.length ? null : row.powder_stock_key,
      factory_id: row.factoryId,
      expected_return_date: lineDate(row),
      price_unit: row.priceUnit,
      unit_price: row.unitPrice,
      unit_area_sqm: row.unit_area_sqm
    })).map(summarize);
  });

  type PowderRow = (typeof powderGroups.value)[number];

  function changePowderTotal(line: PowderRow, value: string) {
    if (!/^\d*$/.test(value) || !Number.isSafeInteger(Number(value))) {
      state.warn('计划数量请填写整支数。');
      return;
    }
    const counts = allocateTubeQuantity(
      Number(value),
      line.items.map(({ row }) => Number(row.order_required))
    );
    line.items.forEach(({ row, group }, index) => changeQuantity(row, String(counts[index]), group.context));
  }
  const powderFactories = (line: PowderRow) =>
    line.first.group.factories.filter(factory =>
      line.items.every(item => item.group.factories.some(other => other.id === factory.id))
    );
  const changePowderFactory = (line: PowderRow, value: string) =>
    line.items.forEach(({ row, group }) => selectPartFactory(row, value, group.context));
  const changePowderDate = (line: PowderRow, value: string | null) =>
    line.items.forEach(({ row }) => {
      row.returnDate = value || '';
    });
  const changePowderPriceUnit = (line: PowderRow, value: OutsourcingPriceUnit) =>
    line.items.forEach(({ row }) => {
      row.priceUnit = value;
    });
  const changePowderPrice = (line: PowderRow, value: string) =>
    line.items.forEach(({ row }) => {
      row.unitPrice = value;
    });

  function powderCellText(line: PowderRow, key: string): string {
    const { row, group } = line.first;
    const bySquare = row.priceUnit === 'SQUARE_METER';
    switch (key) {
      case 'order_required':
      case 'max_quantity':
        return numberText(sumPowderCounts(line.rows.map(item => item[key])));
      case 'purchase_reference':
        return numberText(line.purchase?.quantity);
      case 'quantity':
        return numberText(line.total);
      case 'factory':
        return group.factories.find(factory => factory.id === row.factoryId)?.name || '—';
      case 'return_date':
        return lineDate(row) || '—';
      case 'unit_area_sqm':
        return `${formatOutsourcingMoney(line.area, '—')}㎡`;
      case 'price_unit':
        return bySquare ? '按㎡' : '按支';
      case 'unit_price':
        return `${formatOutsourcingMoney(row.unitPrice)}${bySquare ? ' 元/㎡' : ' 元/支'}`;
      case 'planned_amount':
        return line.rows.some(item => item.quantity.trim()) ? formatOutsourcingMoney(line.amount) : '—';
      default:
        return distinctPowderText(line.rows.map(item => cellText(item, key)));
    }
  }

  return {
    showPowderProducts,
    powderGroups,
    changePowderTotal,
    powderFactories,
    changePowderFactory,
    changePowderDate,
    changePowderPriceUnit,
    changePowderPrice,
    powderCellText
  };
}

export type PowderLines = ReturnType<typeof usePowderLines>;
export type PowderPlanRow = PowderLines['powderGroups']['value'][number];
