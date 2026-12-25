import { componentLineError } from '@/utils/bomComposition';
import { cuttingCalculation } from '@/utils/bomCuttingQuantities';
import { cuttingSpecificationError } from '@/utils/cuttingSpecification';
import { customPurchaseAllowanceRoots, pipePlan } from '@/utils/materialFlow';
import type { BomLineInput, BomSectionInput } from '@/types/bom';
import { decimalFraction, manualTubeMetricError } from '../bomEditorHelpers';
import { isPipeCuttingLine } from './cutting-lines';
import type { BomDocument } from './use-bom-document';
import type { FabricSources } from './use-fabric-sources';

const isNegative = (text: string) => {
  const value = decimalFraction(text);
  return Boolean(text) && (!value || value.numerator < 0n);
};
const isPositive = (text: string) => {
  const value = decimalFraction(text);
  return Boolean(value && value.numerator > 0n);
};
const trimmed = (value: unknown) => String(value || '').trim();
/** 旧单里已有的行；只填了一半的新行虽有编号，仍按新行要求 */
const isSaved = (line: BomLineInput) => Boolean(line.id && !line.never_finished);

/** 没有关联档案的旧辅料，规格、颜色、材质都要选 */
function auxiliaryError(line: BomLineInput) {
  if (!line.source_accessory_product_name_id) return isSaved(line) ? '' : '请先通过“选择辅料”添加辅料品名。';
  if (!line.source_accessory_specification_id) return '请选择规格。';
  if (!line.source_accessory_color_id) return '请选择颜色。';
  return line.source_accessory_material_id ? '' : '请选择材质。';
}

/** 新增行必须先有材料来源 */
function sourceError(section: BomSectionInput, line: BomLineInput) {
  if (section.title === '辅料类') return auxiliaryError(line);
  if (isSaved(line) || line.pending_raw_material) return '';
  if (section.title === '塑料件类' && !line.source_raw_material_id) return '请先通过“选择数据”添加塑料件资料。';
  if (section.title === '包材类' && !line.source_packaging_material_id) return '请先通过“选择包材”添加包材资料。';
  if (section.title === '裁剪明细' && !line.source_cutting_material_id) return '请先通过“选择裁剪”添加半成品资料。';
  return '';
}

function configuredLineError(section: BomSectionInput, line: BomLineInput, prefix: string) {
  if (line.material_catalog_id) {
    const selection = line.material_selection;
    const incomplete = selection && (!Object.keys(selection.attributes ?? {}).length || !line.unit);
    return incomplete ? '请选择具体属性和本次数量单位。' : '';
  }
  const message = sourceError(section, line);
  return message && `${prefix}${message}`;
}

/** 五金：单重、按重量流转、喷塑面积 */
function hardwareError(line: BomLineInput) {
  const weight = trimmed(line.unit_material_weight_kg);
  if (isNegative(weight)) return '的单个材料重量必须是大于或等于 0 的数字。';
  if (trimmed(line.hardware_flow_unit).toUpperCase() === 'KG' && !isPositive(weight)) {
    return '按重量流转，请填写大于 0 的单个材料重量（kg）。';
  }
  if (isNegative(trimmed(line.powder_coating_unit_area_sqm))) return '的喷塑单个面积必须是大于或等于 0 的数字。';
  return '';
}

// 与后端 per_unit_import / carton 同口径，历史用量和纸箱装箱数仍须校验
const isCarton = (name: string) =>
  name.includes('箱') && !/不干胶|贴|箱唛|胶带|标签/.test(name) && /箱$|盒$|外箱|纸箱|展示盒|彩盒|邮购盒/.test(name);

/** 单行填写检查，返回第一条问题；与后端同口径 */
export function useLineValidation({ bom, sections }: BomDocument, { fabricSourceOf }: FabricSources) {
  const cuttingQuantities = (line: BomLineInput) => cuttingCalculation(line, bom.value?.order_quantity);
  const savedLine = (line: BomLineInput) =>
    line.id ? bom.value?.sections.flatMap(section => section.lines).find(item => item.id === line.id) : undefined;

  function componentError(section: BomSectionInput, line: BomLineInput, requireChildren: boolean) {
    const original = savedLine(line);
    // 旧单里没有关联档案的部位和裁片保持可保存
    const legacy = Boolean(
      original &&
      !line.never_finished &&
      original.component_kind === line.component_kind &&
      !original.material_catalog_id
    );
    return componentLineError(line, section, sections.value, requireChildren, !legacy);
  }

  function customAllowanceError(line: BomLineInput, orderQuantity: string) {
    const adjustment = customPurchaseAllowanceRoots(line.purchase_allowance_custom_bar_count);
    if (adjustment === null) return '的采购余量请填写整数，例如 5 或 -5（根）。';
    if (adjustment >= 0n) return '';
    const base = pipePlan(line.length_value, line.unit_consumption, line.tube_cut_piece_count, orderQuantity);
    if (!base || BigInt(base.branch_count) + adjustment >= 1n) return '';
    return `基础采购 ${base.branch_count} 根，扣减后须至少保留 1 根。`;
  }

  function profileError(line: BomLineInput, prefix: string) {
    const orderQuantity = String(bom.value?.order_quantity || '');
    if (line.purchase_allowance_rule === 'CUSTOM') {
      const message = customAllowanceError(line, orderQuantity);
      if (message) return `${prefix}${message}`;
    }
    const plan = pipePlan(line.length_value, line.unit_consumption, line.tube_cut_piece_count, orderQuantity, 3, line);
    if (!plan) {
      return `${prefix}的切割长度、单耗和每根切割支数必须为正整数；原表余量及长料长度须有效，且计算结果不能超出范围。`;
    }
    return manualTubeMetricError(line);
  }

  function cuttingError(line: BomLineInput) {
    if (!isPipeCuttingLine(line) && !fabricSourceOf(line)) return '请选择当前 BOM 中的来源面料。';
    const specificationError = cuttingSpecificationError(line.specification);
    if (specificationError) return specificationError;
    const calculation = cuttingQuantities(line);
    if (calculation.error) return calculation.error;
    if (calculation.mode !== 'legacy') return '';
    if (!isSaved(line)) return '请填写裁片量（片/套）和每成品套数。';
    const saved = savedLine(line);
    if (saved && cuttingCalculation(saved, bom.value?.order_quantity).mode !== 'legacy') {
      return '已采用片/套用量，不能清空全部新参数退回旧口径。';
    }
    return '';
  }

  function legacyCuttingError(line: BomLineInput) {
    if (cuttingQuantities(line).mode !== 'legacy' || !isNegative(trimmed(line.cut_piece_quantity))) return '';
    return '的裁片量必须是大于或等于 0 的数字。';
  }

  function packagingError(line: BomLineInput) {
    const evidence = savedLine(line)?.raw_values?.workbook_quantity as { purchase_basis?: string } | undefined;
    const importedPerUnit = !line.units_per_box && evidence?.purchase_basis === 'per_unit_v1';
    if (importedPerUnit && !isCarton(line.part_name)) return '';
    const units = decimalFraction(line.units_per_box);
    if (units && units.numerator > 0n && (units.numerator * 10000n) % units.denominator === 0n) return '';
    return '的用量（多少成品用一份）必须是最多 4 位小数的正数。';
  }

  function sectionError(section: BomSectionInput, line: BomLineInput) {
    if (section.title === '五金件') return hardwareError(line);
    if (section.title === '包材类') return packagingError(line);
    if (section.title === '裁剪明细') return legacyCuttingError(line);
    return '';
  }

  function checkLine(
    section: BomSectionInput,
    line: BomLineInput,
    options: { index: number; requireChildren: boolean }
  ) {
    const prefix = `“${section.title}”第 ${options.index + 1} 行`;
    const withPrefix = (message: string) => message && `${prefix}${message}`;
    if (line.component_kind) return withPrefix(componentError(section, line, options.requireChildren));
    return (
      (section.section_type === 'PROFILE' && profileError(line, prefix)) ||
      (section.title === '裁剪明细' && withPrefix(cuttingError(line))) ||
      configuredLineError(section, line, prefix) ||
      withPrefix(sectionError(section, line))
    );
  }

  /** 保存前检查：部位必须已有裁片 */
  const lineFieldError = (section: BomSectionInput, line: BomLineInput, index: number) =>
    checkLine(section, line, { index, requireChildren: true });

  /** 编辑窗口应用时检查：部位的裁片可以稍后再加 */
  const draftFieldError = (section: BomSectionInput, line: BomLineInput, index: number) =>
    checkLine(section, line, { index, requireChildren: false });

  return { cuttingQuantities, lineFieldError, draftFieldError };
}

export type LineValidation = ReturnType<typeof useLineValidation>;
