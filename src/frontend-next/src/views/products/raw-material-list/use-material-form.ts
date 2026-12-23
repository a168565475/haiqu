import { computed } from 'vue';
import type { Ref } from 'vue';
import type { FormInstance, FormRules } from 'element-plus';
import { createRawMaterial, fetchRawMaterial, fetchRawMaterialOptions, updateRawMaterial } from '@/api/rawMaterials';
import type {
  RawMaterialBoxShape,
  RawMaterialInformation,
  RawMaterialInput,
  RawMaterialItemType,
  RawMaterialOptions,
  RawMaterialWarehouseOption
} from '@/types/rawMaterial';
import { useRecordForm } from '../shared/use-record-form';
import type { RecordFormEmit, RecordFormTarget } from '../shared/use-record-form';

export interface MaterialForm {
  item_type: RawMaterialItemType | '';
  category: string;
  material_name: string;
  specification: string;
  unit: string;
  color: string;
  /** 老资料里只有文字、没有对应颜色档案的颜色 */
  legacy_color: string;
  material: string;
  is_packaging_auxiliary: boolean;
  box_shape: RawMaterialBoxShape | '';
  notes: string;
  warehouse_key: string;
}

/** 选着它表示沿用老资料的文字颜色，保存时不提交颜色 */
export const LEGACY_COLOR_VALUE = '__legacy_color__';

export const materialRules: FormRules<MaterialForm> = {
  item_type: [{ required: true, message: '请选择类型', trigger: 'change' }],
  category: [{ required: true, message: '请选择类别', trigger: 'change' }],
  material_name: [{ required: true, message: '请输入品名', trigger: 'blur' }],
  specification: [{ required: true, message: '请输入规格', trigger: 'blur' }],
  unit: [{ required: true, message: '请选择单位', trigger: 'change' }],
  warehouse_key: [{ required: true, message: '请选择仓库名称', trigger: 'change' }]
};

export const emptyMaterialOptions = (): RawMaterialOptions => ({
  item_types: [],
  categories: [],
  units: [],
  colors: [],
  warehouses: [],
  box_shapes: []
});

/** 同一个仓库编号可能有新旧两个名称，要一起比较 */
export const warehouseKey = (item: RawMaterialWarehouseOption) =>
  JSON.stringify([item.warehouse_number, item.warehouse_name]);

const emptyForm = (): MaterialForm => ({
  item_type: '',
  category: '',
  material_name: '',
  specification: '',
  unit: '',
  color: '',
  legacy_color: '',
  material: '',
  is_packaging_auxiliary: false,
  box_shape: '',
  notes: '',
  warehouse_key: ''
});

const toForm = (item: RawMaterialInformation): MaterialForm => ({
  item_type: item.item_type,
  category: item.category,
  material_name: item.material_name,
  specification: item.specification,
  unit: item.unit,
  color: item.color || (item.has_legacy_color ? LEGACY_COLOR_VALUE : ''),
  legacy_color: item.has_legacy_color ? item.color_name : '',
  material: item.material,
  is_packaging_auxiliary: item.is_packaging_auxiliary,
  box_shape: item.box_shape,
  notes: item.notes,
  warehouse_key: warehouseKey(item)
});

/** 新增、编辑原料；类别跟着类型走，包装属性只有包材才有 */
export function useMaterialForm(
  target: RecordFormTarget,
  emit: RecordFormEmit,
  formRef: Ref<FormInstance | undefined>
) {
  const record = useRecordForm<MaterialForm, RawMaterialInformation, RawMaterialOptions>(target, emit, {
    noun: '原料',
    optionsFailed: '类别、单位、颜色和仓库选项加载失败，请重试。',
    formRef,
    emptyForm,
    toForm,
    emptyOptions: emptyMaterialOptions,
    fetchOptions: fetchRawMaterialOptions,
    fetchItem: fetchRawMaterial,
    submit,
    check
  });
  const { form, options, loaded, serverErrors } = record;

  const categoryOptions = computed(() => {
    const categories = options.value.categories.filter(item => item.item_type === form.value.item_type);
    const item = loaded.value;
    if (!item || item.item_type !== form.value.item_type) return categories;
    if (categories.some(category => category.id === item.category)) return categories;
    return [
      { id: item.category, item_type: item.item_type, category_name: `${item.category_name}（历史）` },
      ...categories
    ];
  });
  const unitOptions = computed(() => {
    const { units } = options.value;
    const item = loaded.value;
    if (!item || units.some(unit => unit.id === item.unit)) return units;
    return [{ id: item.unit, unit_code: item.unit_code, unit_name: `${item.unit_name}（历史）` }, ...units];
  });
  const colorOptions = computed(() => {
    const colors = options.value.colors.map(({ id, label }) => ({ id, label }));
    const item = loaded.value;
    if (!item?.color || colors.some(color => color.id === item.color)) return colors;
    return [{ id: item.color, label: `${item.color_label || item.color_name}（历史）` }, ...colors];
  });
  const warehouses = computed<RawMaterialWarehouseOption[]>(() => {
    const available = options.value.warehouses;
    const item = loaded.value;
    if (!item || available.some(row => warehouseKey(row) === warehouseKey(item))) return available;
    return [{ warehouse_number: item.warehouse_number, warehouse_name: item.warehouse_name }, ...available];
  });
  const selectedWarehouse = computed(() =>
    warehouses.value.find(item => warehouseKey(item) === form.value.warehouse_key)
  );
  const isPackagingCategory = computed(() => {
    const selected = categoryOptions.value.find(item => item.id === form.value.category);
    return form.value.item_type === 'MATERIAL' && selected?.category_name.replace('（历史）', '') === '包材';
  });
  const warehouseError = computed(() => serverErrors.value.warehouse_name || serverErrors.value.warehouse_number || '');

  function check(): Record<string, string> {
    return selectedWarehouse.value ? {} : { warehouse_name: '请选择有效的仓库。' };
  }

  function submit(value: MaterialForm, id: string, etag: string) {
    const packaging = isPackagingCategory.value;
    const warehouse = selectedWarehouse.value!;
    const payload: RawMaterialInput = {
      item_type: value.item_type as RawMaterialItemType,
      category: value.category,
      material_name: value.material_name.trim(),
      specification: value.specification.trim(),
      unit: value.unit,
      material: value.material.trim(),
      is_packaging_auxiliary: packaging && value.is_packaging_auxiliary,
      box_shape: packaging ? value.box_shape || '' : '',
      notes: value.notes,
      warehouse_number: warehouse.warehouse_number,
      warehouse_name: warehouse.warehouse_name
    };
    // 没动过老颜色就不提交，避免把别人刚选好的正式颜色清掉
    if (value.color !== LEGACY_COLOR_VALUE) payload.color = value.color || null;
    return id ? updateRawMaterial(id, payload, etag) : createRawMaterial(payload);
  }

  function clearPackaging() {
    form.value.is_packaging_auxiliary = false;
    form.value.box_shape = '';
  }

  function changeItemType(itemType: RawMaterialItemType) {
    const selected = options.value.categories.find(item => item.id === form.value.category);
    form.value.item_type = itemType;
    if (selected?.item_type !== itemType) form.value.category = '';
    clearPackaging();
  }

  function changeCategory(category: string) {
    form.value.category = category;
    if (!isPackagingCategory.value) clearPackaging();
  }

  return {
    ...record,
    categoryOptions,
    unitOptions,
    colorOptions,
    warehouses,
    warehouseError,
    isPackagingCategory,
    changeItemType,
    changeCategory
  };
}
