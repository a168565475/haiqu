import { computed } from 'vue';
import { sumWageAmounts } from '@/utils/wageMoney';
import { wageTotal } from '@/utils/wage-total';
import type { OperationPrice } from '@/types/operationScheme';
import type { WorkCountingMode } from '@/types/workshopReporting';
import type { SchemeScope } from './use-scheme-scope';
import { defaultPrice, lineProducts } from './wage-line';
import type { BomOption, FormLine, Operation, PartProduct } from './wage-line';

/** 工价明细：新增行、选部位和裁片、判断是否填写过 */
export function useSchemeLines(scope: SchemeScope) {
  const { context, form, bomItemsForCraft, lineParts, picksParts, usesBomName, isCuttingCraft, selectedPlanCategory } =
    scope;

  const moneyTotal = computed(() =>
    sumWageAmounts(
      form.lines.filter(item => item.status === 'ACTIVE' && lineStarted(item)).map(item => item.declared_price)
    )
  );

  /** 只做一个部位时，明细里不用再选 */
  const onlyPart = computed(() =>
    scope.usesParts.value && lineParts.value.length === 1 ? lineParts.value[0] : undefined
  );

  function defaultCountingMode(): WorkCountingMode {
    const modes: Record<string, WorkCountingMode> = { METAL: 'PIECE', CUTTING: 'SET', SEWING: 'SET' };
    return modes[selectedPlanCategory.value] ?? 'ORDER';
  }

  /** 裁剪方案多半只有一道“整套”：几个部位分开裁，整套的单价不能每个部位都算一遍 */
  const isWholeSetPrice = (operation: Operation | undefined, part: BomOption | undefined) =>
    isCuttingCraft.value && picksParts.value && lineParts.value.length > 1 && operation?.name !== part?.name;

  function emptyLine(operation?: Operation, part: BomOption | undefined = onlyPart.value): FormLine {
    const wholeSetPrice = isWholeSetPrice(operation, part);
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
      ...defaultPrice(wholeSetPrice ? undefined : operation),
      status: 'ACTIVE',
      note: '',
      seededOperationId: operation?.id,
      wholeSetPrice
    };
  }

  /** 方案带出的明细。裁剪一个部位一行，工序名和部位同名的各归各的；车缝的工序属于哪个部位由用户选 */
  function schemeLines(): FormLine[] {
    const operations = scope.operationOptions(form.craftIds[0] || '');
    if (!isCuttingCraft.value) return operations.map(operation => emptyLine(operation));
    const partNames = new Set(bomItemsForCraft.value.map(part => part.name));
    const general = operations.filter(operation => !partNames.has(operation.name));
    return lineParts.value.flatMap(part => {
      const own = operations.filter(operation => operation.name === part.name);
      return (own.length ? own : general).map(operation => emptyLine(operation, part));
    });
  }

  function addLine() {
    form.lines.push(emptyLine());
  }

  function removeLine(index: number) {
    form.lines.splice(index, 1);
  }

  const findOperation = (id: string) => context.value?.operations.find(item => item.id === id);
  const operationName = (id: string) => findOperation(id)?.name;

  /** 用户自己改过或加的行 */
  function lineTouched(line: FormLine) {
    if (!line.seededOperationId || line.seededOperationId !== line.operation_id || line.status !== 'ACTIVE')
      return true;
    if (line.bom_line_id !== (line.seededBomLineId ?? null) || line.previous_price || line.revised_price) return true;
    if ([line.note, line.production_description].some(text => text.trim())) return true;
    return line.price !== line.seededPrice || line.times !== line.seededTimes;
  }

  /** 方案带出的工序原样未动不算填写，提交时略过 */
  function lineStarted(line: FormLine) {
    if (lineTouched(line)) return true;
    // 要选部位的工序，带出单价还不算做；不用选部位的，方案定好价就算填好了
    if (usesBomName.value) return Boolean(line.seededBomLineId && line.price);
    return Boolean(line.price) || line.display_name !== operationName(line.operation_id);
  }

  /** 选了却一道工序都没填的部位；提交前要说清楚，不能悄悄漏掉 */
  const unpricedParts = computed(() => {
    if (!picksParts.value) return [];
    const filled = new Set(form.lines.filter(lineStarted).map(line => line.bom_line_id));
    return lineParts.value.filter(part => !filled.has(part.id));
  });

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
      const operation = findOperation(line.operation_id);
      const part = lineParts.value.find(item => item.id === line.bom_line_id);
      line.wholeSetPrice = isWholeSetPrice(operation, part);
      Object.assign(line, defaultPrice(line.wholeSetPrice ? undefined : operation));
    }
    if (name !== undefined && !usesBomName.value && !line.display_name) line.display_name = name;
  }

  /** 换了部位或改了方案：没动过的行按方案重新带，自己填过的留着，去掉的部位连行一起去掉 */
  function reseed() {
    const chosen = new Set(lineParts.value.map(part => part.id));
    const kept = form.lines.filter(
      line => lineTouched(line) && (!picksParts.value || !line.bom_line_id || chosen.has(line.bom_line_id))
    );
    const sameJob = (line: FormLine, fresh: FormLine) =>
      line.operation_id === fresh.operation_id && (!isCuttingCraft.value || line.bom_line_id === fresh.bom_line_id);
    const merged = schemeLines().flatMap(fresh => {
      const mine = kept.filter(line => sameJob(line, fresh));
      return mine.length ? mine : [fresh];
    });
    form.lines = [...new Set([...merged, ...kept])];
  }

  /** 和方案里不一样的单价、次数；同一道工序填了几种价的，不知道该存哪个，就不存 */
  const priceChanges = computed<OperationPrice[]>(() => {
    const byOperation = new Map<string, FormLine[]>();
    form.lines
      .filter(line => line.status === 'ACTIVE' && lineStarted(line) && line.declared_price && !line.wholeSetPrice)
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

  return {
    moneyTotal,
    emptyLine,
    schemeLines,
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
    reseed,
    bomChanged,
    bomLineId,
    lineTouched,
    unpricedParts
  };
}

export type SchemeLines = ReturnType<typeof useSchemeLines>;
