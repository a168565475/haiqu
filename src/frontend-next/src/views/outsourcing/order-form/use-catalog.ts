import { computed } from 'vue';
import type { TubeSourceContext } from '@/types/tubeOutsourcing';
import { labelProducts } from './plan-text';
import type { FormState } from './use-form-state';

/** 任务、产品、工艺和加工厂的可选范围 */
export function useCatalog(state: FormState) {
  const { entry, options, context, pending, taskId, productId, productIds, productDrafts } = state;
  const { printEntry, sewingEntry } = entry;

  const entryCraft = computed(() => options.value?.crafts?.find(craft => craft.outsourcing_code === entry.craftCode));
  const tasks = computed(() => {
    const allTasks = options.value?.tasks || [];
    if (!sewingEntry || pending.value) return allTasks;
    const id = entryCraft.value?.id;
    if (!id) return [];
    return allTasks
      .map(item => ({
        ...item,
        products: item.products.filter(option => option.craft_ids?.includes(id) && !option.active_sewing_plan)
      }))
      .filter(item => item.products.length);
  });
  const task = computed(() => tasks.value.find(item => item.id === taskId.value));
  const products = computed(() => labelProducts(task.value?.products || []));
  const product = computed(() => products.value.find(item => item.id === productId.value));

  const productPicker = computed(() => !pending.value || Boolean(pending.value.products));
  const selectedProductIds = computed(() => {
    if (productIds.value.length) return productIds.value;
    return productId.value ? [productId.value] : [];
  });
  const productGroups = computed(() =>
    selectedProductIds.value.map(id => ({
      id,
      product: products.value.find(item => item.id === id),
      draft: productDrafts.value.get(id)
    }))
  );
  const combined = computed(() => productPicker.value && selectedProductIds.value.length > 1);

  const craftId = computed(() => pending.value?.craft_id || entryCraft.value?.id || '');
  const orderName = computed(() => {
    if (printEntry) return '裁片丝印外发单';
    if (!sewingEntry) return '管材委外加工单';
    const pendingCraft =
      pending.value && options.value?.crafts?.find(craft => craft.id === pending.value?.craft_id)?.name;
    return `${pendingCraft || '车缝'}外发单`;
  });

  /** 车缝先列本厂，其余顺序不变 */
  function productFactories(sourceContext: TubeSourceContext | null) {
    const available = sourceContext?.factories || options.value?.factories || [];
    if (!sewingEntry) return available;
    const ownId = sourceContext?.internal_sewing_factory_id;
    const own = available.find(item => (ownId ? item.id === ownId : item.name === '本厂'));
    return own && own !== available[0] ? [own, ...available.filter(factory => factory !== own)] : available;
  }
  const factories = computed(() => productFactories(context.value));
  const factoryName = (id: string) => factories.value.find(item => item.id === id)?.name || '—';

  return {
    tasks,
    task,
    products,
    product,
    productPicker,
    selectedProductIds,
    productGroups,
    combined,
    craftId,
    orderName,
    productFactories,
    factories,
    factoryName
  };
}

export type Catalog = ReturnType<typeof useCatalog>;
