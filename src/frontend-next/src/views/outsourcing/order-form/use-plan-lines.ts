import { computed } from 'vue';
import type { TubePendingOrderInput, TubeSourceContext, TubeSourceRow } from '@/types/tubeOutsourcing';
import type { EditorGroup, PlanEntry } from './plan-types';
import type { Catalog } from './use-catalog';
import type { FormState } from './use-form-state';

/** 计划明细行：当前是哪种填法、每行怎么改、哪些行不能改 */
export function usePlanLines(state: FormState, catalog: Catalog) {
  const { entry, context, rows, productId, defaultFactory, returnDate, productSourceErrors } = state;
  const { formLocked, locked, canCreate } = state;
  const { combined, product, productGroups, productFactories, factories } = catalog;
  const { printEntry, sewingEntry, cutting } = entry;

  const partFlow = computed(() => context.value?.part_flow === true);
  const printPieces = computed(() => printEntry || context.value?.screen_print_pieces === true);
  const feesDeferred = computed(() => context.value?.fees_deferred === true);
  const sewingPlan = computed(() => sewingEntry && !printPieces.value);

  const editorGroups = computed<EditorGroup[]>(() => {
    const groups = combined.value
      ? productGroups.value
      : [{ id: productId.value, product: product.value, draft: { context: context.value, rows: rows.value } }];
    return groups.map(group => ({
      id: group.id,
      product: group.product,
      label: group.product?.label || '',
      context: group.draft?.context ?? null,
      rows: group.draft?.rows || [],
      factories: productFactories(group.draft?.context ?? null),
      loadError: productSourceErrors.value.get(group.id)
    }));
  });
  const groupedPrinting = computed(() => printEntry && combined.value);
  const preparedGroups = computed(() =>
    editorGroups.value.filter(group => group.rows.some(row => Number(row.quantity) > 0))
  );
  const powderPlan = computed(() => !cutting && combined.value);
  const fabricPlan = computed(
    () =>
      cutting &&
      combined.value &&
      editorGroups.value.some(group =>
        group.rows.some(
          row =>
            row.fabric_plan_part_key ||
            (sewingPlan.value && group.context?.sewing_inputs && row.component_source_materials?.length)
        )
      )
  );

  const rowUnit = (row: TubeSourceRow) => row.unit || entry.quantityUnit;
  const lineDate = (row: PlanEntry) => row.returnDate ?? returnDate.value;
  const internalPart = (row: PlanEntry, sourceContext = context.value) =>
    Boolean(row.factoryId && row.factoryId === sourceContext?.internal_sewing_factory_id);

  function rowDisabled(row: PlanEntry, group: EditorGroup) {
    // 几款分行填写时，一款还在读取不影响先填其他款；合并成一行的必须等全部读完。
    const separateLines = combined.value && !powderPlan.value && !fabricPlan.value;
    const blocked = separateLines ? formLocked.value : locked.value;
    return blocked || !canCreate.value || Boolean(group.loadError) || !group.context?.ready || row.blockers.length > 0;
  }

  function selectPartFactory(row: PlanEntry, id: string, sourceContext = context.value) {
    row.factoryId = id;
    if (internalPart(row, sourceContext) && row.omittedQuantity === undefined) row.quantity = row.order_required;
  }
  function changeQuantity(row: PlanEntry, value: string, sourceContext: TubeSourceContext | null) {
    const entering = !(Number(row.quantity) > 0) && Number(value) > 0;
    delete row.omittedQuantity;
    row.quantity = value;
    const usable = sourceContext?.factories.some(factory => factory.id === defaultFactory.value);
    if (entering && !row.factoryId && usable) selectPartFactory(row, defaultFactory.value, sourceContext);
  }
  function selectSewingPart(row: PlanEntry, selected: boolean, sourceContext: TubeSourceContext | null) {
    if (!selected) {
      row.omittedQuantity = row.quantity;
      row.quantity = '';
      return;
    }
    const quantity = internalPart(row, sourceContext)
      ? row.order_required
      : (row.omittedQuantity ?? row.order_required);
    changeQuantity(row, quantity, sourceContext);
  }
  function selectPrintPiece(row: PlanEntry, selected: boolean, availableFactories = factories.value) {
    const usable = selected && availableFactories.some(item => item.id === defaultFactory.value);
    row.quantity = selected ? row.order_required : '';
    row.factoryId = usable ? defaultFactory.value : '';
    if (selected) return;
    row.returnDate = null;
    row.unitPrice = '';
  }

  function clearRows() {
    const items = combined.value ? productGroups.value.flatMap(group => group.draft?.rows || []) : rows.value;
    defaultFactory.value = '';
    items.forEach(row => {
      row.quantity = '';
      row.factoryId = '';
      row.returnDate = null;
      row.priceUnit = cutting ? 'PIECE' : 'SQUARE_METER';
      row.unitPrice = '';
    });
  }

  function initialQuantity(row: TubeSourceRow, old: PlanEntry | undefined, printing: boolean) {
    if (!printing) return old?.quantity ?? row.order_required;
    return old?.quantity && !row.blockers.length ? row.order_required : '';
  }

  type SavedLine = TubePendingOrderInput['lines'][number];

  function initialPrice(stored: SavedLine | undefined, old: PlanEntry | undefined) {
    if (stored) return { unitPrice: stored.unit_price ?? '', priceUnit: stored.price_unit || ('PIECE' as const) };
    const usual = cutting ? ('PIECE' as const) : ('SQUARE_METER' as const);
    return { unitPrice: old?.unitPrice ?? '', priceUnit: old?.priceUnit || usual };
  }

  /** 读到 BOM 后生成计划行：优先用待核对请求里的内容，其次保留刷新前已填的内容 */
  function planRows(result: TubeSourceContext, previousRows: PlanEntry[], storedLines?: SavedLine[]): PlanEntry[] {
    const previous = new Map(previousRows.map(row => [row.component_identity, row]));
    const saved = new Map(storedLines?.map(line => [line.component_identity, line]));
    const usable = result.ready && result.factories.some(item => item.id === defaultFactory.value);
    return result.rows.map(row => {
      const old = previous.get(row.component_identity);
      const stored = saved.get(row.component_identity);
      const quantity = storedLines ? '' : initialQuantity(row, old, result.screen_print_pieces === true);
      const line: PlanEntry = {
        ...row,
        ...initialPrice(stored, old),
        quantity: stored?.quantity ?? quantity,
        omittedQuantity: old?.omittedQuantity,
        factoryId: stored?.factory_id ?? old?.factoryId ?? '',
        returnDate: stored?.expected_return_date ?? old?.returnDate ?? null
      };
      const fresh = !stored && !old && Number(line.quantity) > 0;
      if (usable && fresh && !row.blockers.length) selectPartFactory(line, defaultFactory.value, result);
      return line;
    });
  }

  function rowEdited(row: PlanEntry) {
    const quantityEdited = row.quantity.trim() && (printPieces.value || row.quantity !== row.order_required);
    return Boolean(
      row.omittedQuantity !== undefined ||
      row.factoryId ||
      row.returnDate !== null ||
      row.unitPrice.trim() ||
      quantityEdited
    );
  }

  return {
    partFlow,
    printPieces,
    feesDeferred,
    sewingPlan,
    editorGroups,
    groupedPrinting,
    preparedGroups,
    powderPlan,
    fabricPlan,
    rowUnit,
    lineDate,
    internalPart,
    rowDisabled,
    selectPartFactory,
    changeQuantity,
    selectSewingPart,
    selectPrintPiece,
    clearRows,
    planRows,
    rowEdited
  };
}

export type PlanLines = ReturnType<typeof usePlanLines>;
