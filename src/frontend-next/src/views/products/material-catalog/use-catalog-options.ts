import { computed } from 'vue';
import { createClientUuid } from '@/utils/clientUuid';
import type {
  MaterialAllowedUnit,
  MaterialAttributeValue,
  MaterialCatalog,
  MaterialFieldDefinition,
  MaterialScope
} from '@/types/materialCatalog';
import { colorMetadata } from './draft';
import type { CatalogDetail } from './use-catalog-detail';

/** 某个属性在哪一组（原料或喷塑）、哪个形状下面 */
export interface OptionPlace {
  field: MaterialFieldDefinition;
  scope: MaterialScope;
  parentId?: string;
}

function renameUnit(units: MaterialAllowedUnit[], id: string, name: string) {
  const target = units.find(unit => unit.id === id);
  if (!target) throw new Error('该单位已移除，请重新选择。');
  if (units.some(unit => unit.id !== id && unit.scope === target.scope && unit.unit_name === name)) {
    throw new Error('该单位已存在，请修改输入内容。');
  }
  target.unit_name = name;
}

function renameValue(values: MaterialAttributeValue[], id: string, text: string) {
  const target = values.find(option => option.id === id);
  if (!target) throw new Error('该属性已移除，请重新选择。');
  const sameGroup = (option: MaterialAttributeValue) =>
    option.scope === target.scope && option.field_key === target.field_key && option.parent_id === target.parent_id;
  if (values.some(option => option.id !== id && sameGroup(option) && option.value === text)) {
    throw new Error('该选项已存在，请修改输入内容。');
  }
  target.value = text;
}

/** 增删改属性选项只改草稿，点保存才整档提交 */
export function useCatalogOptions(detail: CatalogDetail) {
  const { catalog, definitions, template } = detail;

  const baseFields = computed(() => template.value?.fields.filter(field => field.kind !== 'dimension') ?? []);
  const dimensionFields = computed(() => template.value?.fields.filter(field => field.kind === 'dimension') ?? []);
  const shapes = computed(
    () =>
      catalog.value?.values.filter(
        value =>
          value.scope === 'BASE' &&
          template.value?.fields.some(field => field.key === value.field_key && field.kind === 'shape')
      ) ?? []
  );
  const colorOptions = computed(
    () => catalog.value?.values.filter(value => value.scope === 'BASE' && value.field_key === 'color') ?? []
  );
  const unitOptions = computed(() => {
    const own = catalog.value?.units.filter(row => row.selectable !== false) ?? [];
    const units = [...(definitions.value?.units ?? []), ...own];
    return [...new Map(units.map(unit => [unit.unit_name, unit])).values()];
  });
  const warehouseOptions = computed(
    () => definitions.value?.warehouses.map(row => ({ value: row.id, label: row.warehouse_name })) ?? []
  );

  function optionItems({ field, scope, parentId }: OptionPlace) {
    if (field.kind === 'unit') {
      const units = catalog.value?.units ?? [];
      return units.filter(unit => unit.scope === scope).map(unit => ({ id: unit.id, label: unit.unit_name }));
    }
    const values = catalog.value?.values ?? [];
    return values
      .filter(
        value => value.scope === scope && value.field_key === field.key && (value.parent_id ?? '') === (parentId ?? '')
      )
      .map(value => ({ id: value.id, label: value.value }));
  }

  function requireDraft(): MaterialCatalog {
    const { canEdit, saving, deleting, versionWarning } = detail;
    if (!catalog.value || !canEdit.value || saving.value || deleting.value || versionWarning.value) {
      throw new Error('当前品名不可编辑，请重新读取或检查权限。');
    }
    return catalog.value;
  }

  async function saveOption(place: OptionPlace, value: string) {
    const item = requireDraft();
    const text = value.trim();
    if (!text) throw new Error('请输入选项内容。');
    if (optionItems(place).some(option => option.label === text)) throw new Error('该选项已存在，请修改输入内容。');
    const { field, scope, parentId } = place;
    if (field.kind === 'unit') {
      item.units.push({ id: createClientUuid(), scope, unit_id: '', unit_name: text });
    } else {
      item.values.push({
        id: createClientUuid(),
        scope,
        field_key: field.key,
        value: text,
        parent_id: parentId ?? null
      });
    }
  }

  async function updateOption(field: MaterialFieldDefinition, optionId: string, value: string) {
    const item = requireDraft();
    const text = value.trim();
    if (!text) throw new Error('请输入选项内容。');
    if (field.kind === 'unit') renameUnit(item.units, optionId, text);
    else renameValue(item.values, optionId, text);
  }

  async function removeOption(field: MaterialFieldDefinition, optionId: string) {
    const item = requireDraft();
    if (field.kind === 'unit') {
      item.units = item.units.filter(unit => unit.id !== optionId);
      return;
    }
    const hasDimensions = item.values.some(value => value.parent_id === optionId);
    if (
      hasDimensions &&
      !(await detail.confirmAction('移除形状时，其下尺寸也会从草稿中移除。是否继续？', '移除形状', '移除'))
    )
      return;
    item.values = item.values.filter(value => value.id !== optionId && value.parent_id !== optionId);
  }

  async function saveColorOption(color: MaterialAttributeValue) {
    requireDraft().values.push({
      id: createClientUuid(),
      scope: 'BASE',
      field_key: 'color',
      parent_id: null,
      ...colorMetadata(color)
    });
  }

  async function updateColorOption(optionId: string, color: MaterialAttributeValue) {
    const target = requireDraft().values.find(
      value => value.id === optionId && value.scope === 'BASE' && value.field_key === 'color'
    );
    if (!target) throw new Error('该颜色已移除，请重新选择。');
    Object.assign(target, colorMetadata(color));
  }

  return {
    baseFields,
    dimensionFields,
    shapes,
    colorOptions,
    unitOptions,
    warehouseOptions,
    optionItems,
    saveOption,
    updateOption,
    removeOption,
    saveColorOption,
    updateColorOption
  };
}

export type CatalogOptions = ReturnType<typeof useCatalogOptions>;
