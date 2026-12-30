import { computed, reactive, ref } from 'vue';
import { useRoute } from 'vue-router';
import type { LocationQuery } from 'vue-router';
import { fetchReportingContext } from '@/api/workshopReporting';
import type { ReportingContext } from '@/types/workshopReporting';
import { requiredQuantityOf } from './wage-line';
import type { FormLine } from './wage-line';

const newForm = (query: LocationQuery) => ({
  scheduleProductId: String(query.schedule_product_id || ''),
  workshopId: String(query.workshop_id || ''),
  craftIds: query.craft_id ? [String(query.craft_id)] : ([] as string[]),
  /** 这次做哪几个部位；只有新建车缝、裁剪工价时先选 */
  partIds: [] as string[],
  operationProductName: '',
  remark: '',
  historySourceSchemeId: null as string | null,
  lines: [] as FormLine[]
});

/** 工价方案的范围：任务单、车间、工艺，以及由它们决定的工序和 BOM 部件 */
export function useSchemeScope() {
  const route = useRoute();
  const isChange = computed(() => Boolean(route.params.schemeId));
  const context = ref<ReportingContext | null>(null);
  const groupId = ref<string>();
  const form = reactive(newForm(route.query));

  const scheduleProduct = computed(() => {
    const selected = context.value?.schedule_product;
    if (context.value?.task_member_ids || selected?.id === form.scheduleProductId) return selected || null;
    return context.value?.schedule_products.find(item => item.id === form.scheduleProductId) || null;
  });

  /** 新建时一张任务单只列一项，变更时保留全部排产产品 */
  const taskOptions = computed(() => {
    const products = context.value?.schedule_products || [];
    if (isChange.value) return products;
    const byTask = new Map<string, (typeof products)[number]>();
    products.forEach(product => {
      if (!byTask.has(product.production_task_id) || product.id === form.scheduleProductId) {
        byTask.set(product.production_task_id, product);
      }
    });
    const selected = context.value?.schedule_product;
    if (selected && !byTask.has(selected.production_task_id)) byTask.set(selected.production_task_id, selected);
    return [...byTask.values()];
  });

  const craftOptions = computed(() => context.value?.crafts.filter(item => item.workshop_id === form.workshopId) || []);
  const selectedCraftId = computed({
    get: () => form.craftIds[0] || '',
    set: (value: string) => {
      form.craftIds = value ? [value] : [];
    }
  });
  const selectedCraft = computed(() => craftOptions.value.find(item => item.id === selectedCraftId.value) || null);

  // 金工按车间名称识别，不看工艺有没有绑定计划分类
  function isMetalCraft(craft: ReportingContext['crafts'][number] | null | undefined) {
    return context.value?.workshops.find(item => item.id === craft?.workshop_id)?.name === '金工车间';
  }
  const isMetalWorkshop = computed(() => isMetalCraft(selectedCraft.value));
  const selectedPlanCategory = computed(() =>
    isMetalWorkshop.value ? 'METAL' : selectedCraft.value?.plan_category || ''
  );
  const usesBomName = computed(() => ['METAL', 'CUTTING', 'SEWING'].includes(selectedPlanCategory.value));
  const isSewingCraft = computed(() => selectedPlanCategory.value === 'SEWING');
  const isCuttingCraft = computed(() => selectedPlanCategory.value === 'CUTTING');
  /** 裁剪和车缝都按部位算 */
  const usesParts = computed(() => isSewingCraft.value || isCuttingCraft.value);

  const bomItemsForCraft = computed(() =>
    (context.value?.bom_items || []).filter(item => {
      if (selectedPlanCategory.value === 'METAL') return item.source_type === 'METAL';
      return usesParts.value && item.component_kind === 'SEWN_PART';
    })
  );
  const picksParts = computed(() => usesParts.value && !isChange.value);
  /** 明细里能选的部位：新建时只有先选好的那几个 */
  const lineParts = computed(() =>
    picksParts.value ? bomItemsForCraft.value.filter(item => form.partIds.includes(item.id)) : bomItemsForCraft.value
  );

  const operationProductNameOptions = computed(() => {
    const operations = context.value?.operations || [];
    return [
      ...new Set(operations.filter(item => form.craftIds.includes(item.craft_id)).map(item => item.product_name))
    ].sort();
  });

  function operationOptions(craftId: string) {
    const craft = context.value?.crafts.find(item => item.id === craftId);
    if (!craft || craft.workshop_id !== form.workshopId) return [];
    const operations = context.value?.operations || [];
    return operations.filter(
      item => item.craft_id === craftId && (isMetalCraft(craft) || item.product_name === form.operationProductName)
    );
  }

  const quantityScope = () => ({
    context: context.value,
    orderQuantity: scheduleProduct.value?.order_quantity,
    usesBomName: usesBomName.value,
    planCategory: selectedPlanCategory.value,
    bomItems: bomItemsForCraft.value
  });
  const requiredQuantity = (line: FormLine) => requiredQuantityOf(line, quantityScope());

  function readContext(productId?: string) {
    if (!productId) return fetchReportingContext(productId);
    if (isChange.value && !groupId.value) {
      return fetchReportingContext(productId, 'wage_scheme', undefined, form.craftIds[0]);
    }
    return fetchReportingContext(productId, 'wage_scheme', { craft_id: form.craftIds[0], group_id: groupId.value });
  }

  return {
    isChange,
    context,
    groupId,
    form,
    scheduleProduct,
    taskOptions,
    craftOptions,
    selectedCraftId,
    selectedCraft,
    isMetalCraft,
    isMetalWorkshop,
    selectedPlanCategory,
    usesBomName,
    isSewingCraft,
    isCuttingCraft,
    usesParts,
    picksParts,
    lineParts,
    bomItemsForCraft,
    operationProductNameOptions,
    operationOptions,
    quantityScope,
    requiredQuantity,
    readContext
  };
}

export type SchemeScope = ReturnType<typeof useSchemeScope>;
