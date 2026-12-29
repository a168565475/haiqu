import { computed } from 'vue';
import { sumWageAmounts } from '@/utils/wageMoney';
import { wageTotal } from '@/utils/wage-total';
import type { OperationPrice } from '@/types/operationScheme';
import type { WorkCountingMode } from '@/types/workshopReporting';
import type { SchemeScope } from './use-scheme-scope';
import { defaultPrice, lineProducts } from './wage-line';
import type { FormLine, Operation, PartProduct } from './wage-line';

/** 工价明细：新增行、选部位和裁片、判断是否填写过 */
export function useSchemeLines(scope: SchemeScope) {
  const { context, form, bomItemsForCraft, usesBomName, isCuttingCraft, selectedPlanCategory } = scope;

  const moneyTotal = computed(() =>
    sumWageAmounts(
      form.lines.filter(item => item.status === 'ACTIVE' && lineStarted(item)).map(item => item.declared_price)
    )
  );

  /** 车缝只剩一个部位在本厂做时，不用再选 */
  const onlyPart = computed(() =>
    scope.isSewingCraft.value && bomItemsForCraft.value.length === 1 ? bomItemsForCraft.value[0] : undefined
  );

  function defaultCountingMode(): WorkCountingMode {
    const modes: Record<string, WorkCountingMode> = { METAL: 'PIECE', CUTTING: 'GROUP', SEWING: 'SET' };
    return modes[selectedPlanCategory.value] ?? 'ORDER';
  }

  function emptyLine(operation?: Operation): FormLine {
    const part = onlyPart.value;
    return {
      bom_line_id: part?.id ?? null,
      seededBomLineId: part?.id,
      craft_id: form.craftIds[0] || '',
      operation_id: operation?.id || '',
      display_name: usesBomName.value ? (part?.label ?? '') : operation?.name || '',
      counting_mode: defaultCountingMode(),
      production_description: '',
      previous_price: null,
      revised_price: null,
      ...defaultPrice(operation),
      status: 'ACTIVE',
      note: '',
      seededOperationId: operation?.id
    };
  }

  function addLine() {
    form.lines.push(emptyLine());
  }

  function removeLine(index: number) {
    form.lines.splice(index, 1);
  }

  const findOperation = (id: string) => context.value?.operations.find(item => item.id === id);
  const operationName = (id: string) => findOperation(id)?.name;

  /** 方案带出的工序原样未动不算填写，提交时略过 */
  function lineStarted(line: FormLine) {
    if (!line.seededOperationId || line.seededOperationId !== line.operation_id || line.status !== 'ACTIVE')
      return true;
    const pickedPart = line.bom_line_id !== (line.seededBomLineId ?? null) || line.bom_line_ids?.length;
    if (pickedPart || line.previous_price || line.revised_price) return true;
    if ([line.note, line.production_description].some(text => text.trim())) return true;
    if (line.price !== line.seededPrice || line.times !== line.seededTimes) return true;
    // 要选部位的工序，带出单价还不算做；不用选部位的，方案定好价就算填好了
    if (usesBomName.value) return Boolean(line.seededBomLineId && line.price);
    return Boolean(line.price) || line.display_name !== operationName(line.operation_id);
  }

  /** 带出了工价、还没选部位的工序，提交时不算，要让用户看得见 */
  const skippedCount = computed(() => form.lines.filter(line => line.price && !lineStarted(line)).length);

  /** 整单各款色；单款时就是这一款 */
  const taskProducts = computed<PartProduct[]>(() => {
    const { task_members: members, task_member_ids: ids } = context.value ?? {};
    if (members?.length) {
      return members.map((item, index) => ({
        id: ids?.[index] ?? String(index),
        color: item.color || item.name,
        material: '',
        quantity: item.quantity,
        unit: item.unit
      }));
    }
    const product = scope.scheduleProduct.value;
    if (!product) return [];
    const { id, product_color: color, order_quantity: quantity, unit_name: unit } = product;
    return [{ id, color: color || product.product_name, material: '', quantity: Number(quantity), unit }];
  });
  const productsOf = (line: FormLine) => lineProducts(line, scope.quantityScope(), taskProducts.value);

  function priceChanged(line: FormLine) {
    line.declared_price = wageTotal(line.price, line.times);
  }

  function operationChanged(line: FormLine) {
    const name = operationName(line.operation_id);
    line.work_item_id = undefined;
    // 没自己填过单价的，跟着换成这道工序定好的
    if (!line.price || (line.price === line.seededPrice && line.times === line.seededTimes)) {
      Object.assign(line, defaultPrice(findOperation(line.operation_id)));
    }
    if (name !== undefined && !usesBomName.value && !line.display_name) line.display_name = name;
  }

  /** 编辑方案存完回来：新工序补一行，删掉的去掉，没改过的价格换成新的；已经填的不动 */
  function syncOperations(operations: Operation[]) {
    const current = new Map(operations.map(operation => [operation.id, operation]));
    form.lines = form.lines.filter(
      line => current.has(line.operation_id) || !line.seededOperationId || lineStarted(line)
    );
    form.lines.forEach(line => {
      const untouched = line.seededOperationId && line.price === line.seededPrice && line.times === line.seededTimes;
      if (untouched) Object.assign(line, defaultPrice(current.get(line.operation_id)));
    });
    const listed = new Set(form.lines.map(line => line.operation_id));
    form.lines.push(...operations.filter(operation => !listed.has(operation.id)).map(emptyLine));
  }

  /** 和方案里不一样的单价、次数；同一道工序填了几种价的，不知道该存哪个，就不存 */
  const priceChanges = computed<OperationPrice[]>(() => {
    const byOperation = new Map<string, FormLine[]>();
    form.lines
      .filter(line => line.status === 'ACTIVE' && lineStarted(line) && line.declared_price)
      .forEach(line => byOperation.set(line.operation_id, [...(byOperation.get(line.operation_id) ?? []), line]));
    return [...byOperation].flatMap(([id, [first, ...others]]) => {
      const saved = defaultPrice(findOperation(id));
      const same = others.every(line => line.price === first!.price && line.times === first!.times);
      if (!same || (saved.price === first!.price && saved.times === first!.times)) return [];
      return [{ id, unit_price: first!.price, times_per_product: Number(first!.times) }];
    });
  });

  function bomChanged(line: FormLine) {
    line.display_name = bomItemsForCraft.value.find(item => item.id === line.bom_line_id)?.label || '';
  }

  function bomLineId(componentIdentity: string | null | undefined) {
    return (context.value?.bom_items || []).find(item => item.component_identity === componentIdentity)?.id || null;
  }

  const selectedIds = (line: FormLine) => line.bom_line_ids ?? (line.bom_line_id ? [line.bom_line_id] : []);
  const cuttingChoices = computed(() => new Map(bomItemsForCraft.value.map(item => [item.id, item.cutting_choice])));

  function cuttingIds(line: FormLine) {
    return [...new Set(selectedIds(line).map(id => cuttingChoices.value.get(id)?.ids[0] ?? id))];
  }

  /** 同名不同规格的裁片合成一项；当前 BOM 已没有的旧裁片仍列出来 */
  function cuttingOptions(line: FormLine) {
    const current = bomItemsForCraft.value
      .filter(item => !item.cutting_choice || item.cutting_choice.ids[0] === item.id)
      .map(item => ({ id: item.id, label: item.cutting_choice?.label || item.display_label || item.label }));
    const removed = (line.savedCuttingComponents || [])
      .filter(item => !bomLineId(item.component_identity))
      .map(item => ({ id: item.component_identity, label: item.name }));
    return [...current, ...removed];
  }

  function cuttingChanged(line: FormLine, ids: string[]) {
    const previous = new Set(selectedIds(line));
    line.bom_line_id = null;
    line.bom_line_ids = ids.flatMap(id => {
      const group = cuttingChoices.value.get(id)?.ids ?? [id];
      // 修改旧工价时，保留原先只选了部分款色的范围，重新勾选才带入全部
      const kept = group.filter(source => previous.has(source));
      return kept.length ? kept : group;
    });
    line.counting_mode = 'GROUP';
    line.work_item_id = undefined;
    line.display_name = '';
  }

  const countingModeText = (line: FormLine) =>
    !isCuttingCraft.value || line.counting_mode === 'GROUP' ? '按套' : '按片';

  return {
    moneyTotal,
    emptyLine,
    addLine,
    removeLine,
    operationName,
    lineStarted,
    operationChanged,
    skippedCount,
    taskProducts,
    productsOf,
    priceChanged,
    priceChanges,
    syncOperations,
    bomChanged,
    bomLineId,
    cuttingIds,
    cuttingOptions,
    cuttingChanged,
    countingModeText
  };
}

export type SchemeLines = ReturnType<typeof useSchemeLines>;
