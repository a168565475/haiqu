import { computed, ref, shallowRef, watch } from 'vue';
import type { Ref } from 'vue';
import type { FormInstance, FormRules } from 'element-plus';
import {
  createProductCatalogEditor,
  fetchProductCatalogEditor,
  fetchProductCatalogNames,
  fetchProductCatalogOptions,
  saveProductCatalogEditor
} from '@/api/productCatalog';
import type {
  ProductCatalog,
  ProductCatalogEditorRow,
  ProductCatalogName,
  ProductCatalogOptions
} from '@/types/productCatalog';
import { useRecordForm } from '../shared/use-record-form';
import { emptyRow, rowIssues, toRow, trimChangedLists } from './draft';

export interface ProductForm extends ProductCatalogEditorRow {
  category_id: string;
  name: string;
}

interface LoadedProduct {
  group: ProductCatalogName;
  product: ProductCatalog;
}

export interface ProductFormTarget {
  visible: () => boolean;
  /** 空表示新增 */
  product: () => ProductCatalog | undefined;
}

export interface ProductFormEmit {
  (event: 'saved', categoryId: string): void;
  (event: 'update:modelValue', value: boolean): void;
}

export const productRules: FormRules<ProductForm> = {
  category_id: [{ required: true, message: '请选择主品类', trigger: 'change' }],
  name: [{ required: true, whitespace: true, message: '请输入品名', trigger: 'blur' }]
};

const emptyForm = (): ProductForm => ({ category_id: '', name: '', ...emptyRow() });

function rowOf({ category_id: _category, name: _name, ...row }: ProductForm): ProductCatalogEditorRow {
  return row;
}

/** 品名和产品一起保存：同一主品类下已有这个品名就加进去，没有就新建品名 */
export function useProductForm(
  target: ProductFormTarget,
  emit: ProductFormEmit,
  formRef: Ref<FormInstance | undefined>
) {
  /** 打开时读到的内容，用来判断哪些改过 */
  const opened = shallowRef<LoadedProduct>();
  const names = ref<ProductCatalogName[]>([]);
  const namesError = ref('');
  let namesRequest = 0;

  async function fetchItem(id: string) {
    const { data, etag } = await fetchProductCatalogEditor(target.product()!.name_id);
    const product = data.products.find(item => item.id === id);
    if (!product) throw new Error('产品已不存在');
    opened.value = { group: data.name, product };
    return { data: opened.value, etag };
  }

  async function submit(form: ProductForm, id: string, etag: string) {
    const old = id ? toRow(opened.value!.product) : undefined;
    const row = trimChangedLists(rowOf(form), old);
    const change = { products: [row], delete_product_ids: [] };
    if (id) {
      const { group } = opened.value!;
      const name = form.name === group.name ? group.name : form.name.trim();
      return saveProductCatalogEditor(group.id, { name, ...change }, etag);
    }
    const name = form.name.trim();
    const existing = (await fetchProductCatalogNames({ category_id: form.category_id })).find(
      item => item.name === name
    );
    if (!existing) {
      return createProductCatalogEditor({ category_id: form.category_id, name, products: [row] });
    }
    const current = await fetchProductCatalogEditor(existing.id);
    return saveProductCatalogEditor(existing.id, { name: existing.name, ...change }, current.etag);
  }

  const record = useRecordForm<ProductForm, LoadedProduct, ProductCatalogOptions>(
    { visible: target.visible, recordId: () => target.product()?.id },
    notify,
    {
      noun: '产品',
      optionsFailed: '主品类和单位选项加载失败，请重试。',
      formRef,
      emptyForm,
      toForm: ({ group, product }) => ({ category_id: group.category_id, name: group.name, ...toRow(product) }),
      emptyOptions: () => ({ categories: [], units: [], scales: [] }),
      fetchOptions: fetchProductCatalogOptions,
      fetchItem,
      submit,
      check
    }
  );
  const { form, options, loaded, editing } = record;

  /** 保存后带上主品类，列表好定位到这条产品 */
  function notify(event: 'saved' | 'update:modelValue', value = false) {
    if (event === 'saved') emit(event, form.value.category_id);
    else emit(event, value);
  }

  function check(): Record<string, string> {
    const old = loaded.value && toRow(loaded.value.product);
    return rowIssues(trimChangedLists(rowOf(form.value), old), old, options.value.units);
  }

  /** 已停用的旧单位仍要显示，但不能重新选 */
  const unitOptions = computed(() => {
    const { units } = options.value;
    const old = loaded.value?.product.unit;
    const current = units.map(value => ({ value, disabled: false }));
    return old && !units.includes(old) ? [{ value: old, disabled: true }, ...current] : current;
  });
  const scaleOptions = computed(() =>
    [...new Set(['常规', '定制', ...options.value.scales, form.value.scale])].filter(Boolean)
  );
  /** 改名会一起影响的产品数 */
  const sharedCount = computed(() => loaded.value?.group.product_count ?? 0);

  async function loadNames(categoryId: string) {
    namesRequest += 1;
    const request = namesRequest;
    names.value = [];
    namesError.value = '';
    if (!categoryId) return;
    try {
      const result = await fetchProductCatalogNames({ category_id: categoryId });
      if (request === namesRequest) names.value = result;
    } catch {
      if (request === namesRequest) namesError.value = '已有品名读取失败，可以直接输入品名。';
    }
  }

  function suggestNames(keyword: string, show: (items: { value: string; count: number }[]) => void) {
    const text = keyword.trim();
    show(
      names.value
        .filter(item => item.name.includes(text))
        .map(item => ({ value: item.name, count: item.product_count }))
    );
  }

  watch(
    () => [target.visible() && !editing.value, form.value.category_id] as const,
    ([creating, categoryId]) => {
      if (creating) loadNames(categoryId);
    }
  );

  return { ...record, unitOptions, scaleOptions, sharedCount, namesError, suggestNames };
}
