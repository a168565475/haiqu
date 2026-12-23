import { computed } from 'vue';
import type { Ref } from 'vue';
import type { FormInstance, FormRules } from 'element-plus';
import { createProduct, fetchProduct, fetchProductOptions, updateProduct } from '@/api/products';
import type { ProductInformation, ProductInformationInput, ProductOptions } from '@/types/product';
import { useRecordForm } from '../shared/use-record-form';
import type { RecordFormEmit, RecordFormTarget } from '../shared/use-record-form';

export const productRules: FormRules<ProductInformationInput> = {
  product_number: [{ required: true, message: '请输入品号', trigger: 'blur' }],
  category: [{ required: true, message: '请选择产品类别', trigger: 'change' }],
  product_name: [{ required: true, message: '请输入品名', trigger: 'blur' }],
  specification: [{ required: true, message: '请输入规格', trigger: 'blur' }],
  unit: [{ required: true, message: '请选择单位', trigger: 'change' }],
  product_item: [{ required: true, message: '请选择货号', trigger: 'change' }],
  scale: [{ required: true, message: '请选择规模', trigger: 'change' }],
  status: [{ required: true, message: '请选择状态', trigger: 'change' }]
};

const emptyForm = (): ProductInformationInput => ({
  product_number: '',
  product_code: '',
  category: '',
  product_name: '',
  specification: '',
  unit: '',
  product_item: '',
  warehouse_number: '',
  warehouse_name: '',
  scale: 'CUSTOM',
  status: 'ACTIVE'
});

const toForm = (product: ProductInformation): ProductInformationInput => ({
  product_number: product.product_number,
  product_code: product.product_code,
  category: product.category,
  product_name: product.product_name,
  specification: product.specification,
  unit: product.unit,
  product_item: product.product_item,
  warehouse_number: product.warehouse_number,
  warehouse_name: product.warehouse_name,
  scale: product.scale,
  status: product.status
});

function submit(form: ProductInformationInput, id: string, etag: string) {
  const payload = Object.fromEntries(
    Object.entries(form).map(([key, value]) => [key, value.trim()])
  ) as unknown as ProductInformationInput;
  return id ? updateProduct(id, payload, etag) : createProduct(payload);
}

/** 新增、编辑产品；已停用的类别、单位、货号仍以“历史”显示，不会丢 */
export function useProductForm(target: RecordFormTarget, emit: RecordFormEmit, formRef: Ref<FormInstance | undefined>) {
  const record = useRecordForm<ProductInformationInput, ProductInformation, ProductOptions>(target, emit, {
    noun: '产品',
    optionsFailed: '类别、单位和货号选项加载失败，请重试。',
    formRef,
    emptyForm,
    toForm,
    emptyOptions: () => ({ categories: [], units: [], items: [] }),
    fetchOptions: fetchProductOptions,
    fetchItem: fetchProduct,
    submit,
    check
  });
  const { form, options, loaded } = record;

  const categoryOptions = computed(() => {
    const { categories } = options.value;
    const product = loaded.value;
    if (!product || categories.some(item => item.id === product.category)) return categories;
    return [{ id: product.category, category_name: `${product.category_name}（历史）` }, ...categories];
  });
  const unitOptions = computed(() => {
    const { units } = options.value;
    const product = loaded.value;
    if (!product || units.some(item => item.id === product.unit)) return units;
    return [{ id: product.unit, unit_code: product.unit_code, unit_name: `${product.unit_name}（历史）` }, ...units];
  });
  const productItemOptions = computed(() => {
    if (!form.value.category) return [];
    const items = options.value.items.filter(item => item.category_id === form.value.category);
    const product = loaded.value;
    const keepsItem = product && product.product_item === form.value.product_item;
    if (!keepsItem || items.some(item => item.id === product.product_item)) return items;
    return [
      {
        id: product.product_item,
        item_number: `${product.item_number}（历史：${product.item_category_name}）`,
        category_id: product.item_category_id,
        category_name: product.item_category_name
      },
      ...items
    ];
  });

  const relationMismatch = computed(() => {
    const selected = productItemOptions.value.find(item => item.id === form.value.product_item);
    return Boolean(selected && form.value.category && selected.category_id !== form.value.category);
  });

  /** 历史上类别和货号就不匹配的，两个都没改时允许原样保存 */
  function check(): Record<string, string> {
    const product = loaded.value;
    const untouched =
      product?.category_item_mismatch &&
      form.value.category === product.category &&
      form.value.product_item === product.product_item;
    return relationMismatch.value && !untouched ? { product_item: '货号必须属于所选产品类别。' } : {};
  }

  function changeCategory(category: string) {
    form.value.category = category;
    const selected = options.value.items.find(item => item.id === form.value.product_item);
    if (selected && selected.category_id !== category) form.value.product_item = '';
  }

  return { ...record, categoryOptions, unitOptions, productItemOptions, relationMismatch, changeCategory };
}
