import type { Ref } from 'vue';
import type { BomEditorReferenceOptions, BomLineInput, BomProductColorOption } from '@/types/bom';

interface EditorSelectOption {
  id: string;
  label: string;
  disabled?: boolean;
}

/** 已停用的选项仍要显示原值，但不能再选 */
function optionsWithDisabledSnapshot(
  options: EditorSelectOption[],
  saved: { id: string | null; label: string; fallback: string }
) {
  if (!saved.id || options.some(item => item.id === saved.id)) return options;
  return [{ id: saved.id, label: saved.label.trim() || saved.fallback, disabled: true }, ...options];
}

function fabricColorSnapshot(line: BomLineInput) {
  return [line.fabric_color_card, line.fabric_color_name, line.fabric_color_code].filter(Boolean).join(' / ');
}

function formatProductColor(item: BomProductColorOption) {
  return [item.color_card, item.color_name, item.color_code].filter(Boolean).join(' / ');
}

function formatHardwareColor(value: string) {
  if (!value || value === '/') return '无颜色（/）';
  return value;
}

/** 没有关联材料档案的旧明细：辅料和面料按生产维护选项填写 */
export function useLegacyLineOptions(editorReferenceOptions: Ref<BomEditorReferenceOptions | null>) {
  function auxiliaryProductForLine(line: BomLineInput) {
    return editorReferenceOptions.value?.auxiliary_products.find(
      item => item.id === line.source_accessory_product_name_id
    );
  }

  function auxiliaryLineHasActiveProduct(line: BomLineInput) {
    return Boolean(auxiliaryProductForLine(line));
  }

  function auxiliarySpecifications(line: BomLineInput) {
    return auxiliaryProductForLine(line)?.specifications || [];
  }

  function auxiliarySpecificationOptions(line: BomLineInput) {
    return optionsWithDisabledSnapshot(
      auxiliarySpecifications(line).map(item => ({ id: item.id, label: item.specification_value })),
      { id: line.source_accessory_specification_id, label: line.specification, fallback: '已停用规格' }
    );
  }

  function auxiliaryColors(line: BomLineInput) {
    return auxiliaryProductForLine(line)?.colors || [];
  }

  function auxiliaryColorOptions(line: BomLineInput) {
    return optionsWithDisabledSnapshot(
      auxiliaryColors(line).map(item => ({ id: item.id, label: item.color_name })),
      { id: line.source_accessory_color_id, label: line.accessory_color, fallback: '已停用颜色' }
    );
  }

  function auxiliaryMaterialOptions(line: BomLineInput) {
    return optionsWithDisabledSnapshot(
      (editorReferenceOptions.value?.accessory_materials || []).map(item => ({
        id: item.id,
        label: item.material_name
      })),
      { id: line.source_accessory_material_id, label: line.material, fallback: '已停用材质' }
    );
  }

  function setAuxiliarySpecification(line: BomLineInput, value: string | null | undefined) {
    const option = auxiliarySpecifications(line).find(item => item.id === value);
    line.source_accessory_specification_id = option?.id || null;
    line.specification = option?.specification_value || '';
  }

  function setAuxiliaryColor(line: BomLineInput, value: string | null | undefined) {
    const option = auxiliaryColors(line).find(item => item.id === value);
    line.source_accessory_color_id = option?.id || null;
    line.accessory_color = option?.color_name || '';
  }

  function setAuxiliaryMaterial(line: BomLineInput, value: string | null | undefined) {
    const option = editorReferenceOptions.value?.accessory_materials.find(item => item.id === value);
    line.source_accessory_material_id = option?.id || null;
    line.material = option?.material_name || '';
  }

  function fabricSpecificationOptions(line: BomLineInput) {
    return optionsWithDisabledSnapshot(
      (editorReferenceOptions.value?.fabric_specifications || []).map(item => ({
        id: item.id,
        label: item.specification_name
      })),
      { id: line.source_fabric_specification_id, label: line.specification, fallback: '已停用规格' }
    );
  }

  function fabricMaterialOptions(line: BomLineInput) {
    return optionsWithDisabledSnapshot(
      (editorReferenceOptions.value?.fabric_materials || []).map(item => ({ id: item.id, label: item.material_name })),
      { id: line.source_fabric_material_id, label: line.material, fallback: '已停用材质' }
    );
  }

  function fabricWidthOptions(line: BomLineInput) {
    return optionsWithDisabledSnapshot(
      (editorReferenceOptions.value?.fabric_widths || []).map(item => ({ id: item.id, label: item.width_value })),
      { id: line.source_fabric_width_id, label: line.fabric_width, fallback: '已停用门幅' }
    );
  }

  function fabricColorOptions(line: BomLineInput) {
    return optionsWithDisabledSnapshot(
      (editorReferenceOptions.value?.product_colors || []).map(item => ({
        id: item.id,
        label: formatProductColor(item)
      })),
      { id: line.source_product_color_id, label: fabricColorSnapshot(line), fallback: '已停用色卡资料' }
    );
  }

  function setFabricSpecification(line: BomLineInput, value: string | null | undefined) {
    const option = editorReferenceOptions.value?.fabric_specifications.find(item => item.id === value);
    line.source_fabric_specification_id = option?.id || null;
    line.specification = option?.specification_name || '';
  }

  function setFabricMaterial(line: BomLineInput, value: string | null | undefined) {
    const option = editorReferenceOptions.value?.fabric_materials.find(item => item.id === value);
    line.source_fabric_material_id = option?.id || null;
    line.material = option?.material_name || '';
  }

  function setFabricWidth(line: BomLineInput, value: string | null | undefined) {
    const option = editorReferenceOptions.value?.fabric_widths.find(item => item.id === value);
    line.source_fabric_width_id = option?.id || null;
    line.fabric_width = option?.width_value || '';
  }

  function setFabricColor(line: BomLineInput, value: string | null | undefined) {
    const option = editorReferenceOptions.value?.product_colors.find(item => item.id === value);
    line.source_product_color_id = option?.id || null;
    line.fabric_color_card = option?.color_card || '';
    line.fabric_color_code = option?.color_code || '';
    line.fabric_color_name = option?.color_name || '';
  }

  return {
    auxiliaryLineHasActiveProduct,
    auxiliarySpecificationOptions,
    auxiliaryColorOptions,
    auxiliaryMaterialOptions,
    setAuxiliarySpecification,
    setAuxiliaryColor,
    setAuxiliaryMaterial,
    fabricSpecificationOptions,
    fabricMaterialOptions,
    fabricWidthOptions,
    fabricColorOptions,
    fabricColorSnapshot,
    setFabricSpecification,
    setFabricMaterial,
    setFabricWidth,
    setFabricColor,
    formatHardwareColor
  };
}

export type LegacyLineOptions = ReturnType<typeof useLegacyLineOptions>;
