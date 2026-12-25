import { reactive, ref, watch } from 'vue';
import { componentParent, componentSource, isPartChild } from '@/utils/bomComposition';
import { pipePlan } from '@/utils/materialFlow';
import type { BomLineInput, BomSectionInput } from '@/types/bom';
import { decimalFraction } from '../bomEditorHelpers';
import type { BomDocument } from './use-bom-document';
import type { MissingSpecification } from './missing-specification';
import type { LineValidation } from './use-line-validation';
import type { TubeRows } from './use-tube-rows';

export type LineField =
  | 'part_name'
  | 'length_value'
  | 'unit_consumption'
  | 'tube_cut_piece_count'
  | 'source_raw_bar_length_m'
  | 'units_per_box'
  | 'unit_material_weight_kg'
  | 'specification'
  | 'component_count'
  | 'component_children'
  | 'component_source'
  /** 表格里没有、要到编辑窗口补的内容 */
  | 'dialog';
type LineErrors = Partial<Record<LineField, string>>;

const tubeCounts = ['length_value', 'unit_consumption', 'tube_cut_piece_count'] as const;
const trimmed = (value: unknown) => String(value ?? '').trim();
const isCount = (value: unknown) => /^\d+(?:\.0+)?$/.test(trimmed(value)) && Number(value) > 0;
const isAmount = (value: unknown) => {
  const amount = decimalFraction(trimmed(value));
  return Boolean(amount && amount.numerator >= 0n);
};

/** 部位和裁片：与保存时的检查同口径，分到各个格子里提示 */
function componentErrors(section: BomSectionInput, line: BomLineInput, sources: BomLineInput[]): LineErrors {
  const errors: LineErrors = {};
  const isPiece = line.component_kind === 'CUT_PIECE';
  if (!isCount(isPiece ? line.pieces_per_part : line.parts_per_product)) errors.component_count = '填正整数';
  if (!isPiece) {
    if (!section.lines.some(piece => isPartChild(piece, line))) errors.component_children = '至少加一种裁片';
    return errors;
  }
  if (!componentParent(line, section.lines)) errors.dialog = '没有归属的部位，点“编辑”选';
  if (!componentSource(line, sources)) errors.component_source = '选本单的面料';
  if (['', '/', '-', '--', '—'].includes(trimmed(line.specification))) errors.specification = '填实际尺寸';
  return errors;
}

/** 表格里每一格的检查。离开填过的格子就提示；点了保存没通过，再把没填的也标出来 */
export function useLineErrors(parts: {
  document: BomDocument;
  validation: LineValidation;
  tubes: TubeRows;
  specification: MissingSpecification;
}) {
  const { validation, tubes } = parts;
  const { bom, sections } = parts.document;
  const { missingSpecification } = parts.specification;
  const touched = reactive(new Map<BomLineInput, Set<LineField>>());
  const checkAll = ref(false);

  // 换成服务器返回的整单后，重新从“没有检查过”开始
  watch(bom, () => {
    checkAll.value = false;
    touched.clear();
  });

  function nameError(section: BomSectionInput, line: BomLineInput) {
    if (!trimmed(line.part_name)) return '请选择品名';
    const selection = line.material_selection;
    if (!selection || line.component_kind) return '';
    if (!Object.keys(selection.attributes ?? {}).length || !line.unit) return '请选规格和单位';
    const missing = missingSpecification(section.title, line);
    return missing && `还缺${missing}`;
  }

  /** 去掉“第几行”的前缀，提示就显示在这一行里 */
  function remainingMessage(section: BomSectionInput, line: BomLineInput) {
    const index = section.lines.indexOf(line);
    const message = validation.draftFieldError(section, line, index);
    return message.replace(`“${section.title}”第 ${index + 1} 行`, '').replace(/^的/, '');
  }

  function tubeErrors(section: BomSectionInput, line: BomLineInput): LineErrors {
    const errors: LineErrors = {};
    tubeCounts.forEach(field => {
      if (!isCount(line[field])) errors[field] = '填正整数';
    });
    if (Object.keys(errors).length) return errors;
    const [length, usage, cuts] = tubeCounts.map(field => trimmed(line[field]));
    const rawLength = trimmed(line.source_raw_bar_length_m);
    const quantity = String(bom.value?.order_quantity || '');
    if (rawLength && !pipePlan(length, usage, cuts, quantity, 3, { source_raw_bar_length_m: rawLength })) {
      const valid = /^\d+(?:\.\d{1,3})?$/.test(rawLength);
      return { source_raw_bar_length_m: valid ? `不够切 ${cuts} 支` : '最多 3 位小数' };
    }
    const message = nameError(section, line) ? '' : remainingMessage(section, line) || tubes.tubeFormulaError(line);
    return message ? { dialog: message } : {};
  }

  function materialErrors(section: BomSectionInput, line: BomLineInput): LineErrors {
    const errors: LineErrors = {};
    if (section.title === '包材类') {
      if (!nameError(section, line) && remainingMessage(section, line)) errors.units_per_box = '填正数，最多 4 位小数';
      return errors;
    }
    if (trimmed(line.unit_consumption) && !isAmount(line.unit_consumption)) errors.unit_consumption = '填数字';
    if (
      section.title === '五金件' &&
      trimmed(line.unit_material_weight_kg) &&
      !isAmount(line.unit_material_weight_kg)
    ) {
      errors.unit_material_weight_kg = '填数字';
    }
    return errors;
  }

  const sourceLines = () =>
    sections.value.filter(item => ['面料类', '辅料类'].includes(item.title)).flatMap(item => item.lines);

  function sectionErrors(section: BomSectionInput, line: BomLineInput): LineErrors {
    let errors: LineErrors;
    if (section.section_type === 'PROFILE') errors = tubeErrors(section, line);
    else if (section.title !== '裁剪明细') errors = materialErrors(section, line);
    // 旧口径的裁片仍在品名上提示
    else errors = line.component_kind ? componentErrors(section, line, sourceLines()) : {};
    const name = nameError(section, line);
    return name ? { part_name: name, ...errors } : errors;
  }

  function allErrors(line: BomLineInput): LineErrors {
    const section = sections.value.find(item => item.lines.includes(line));
    return section ? sectionErrors(section, line) : {};
  }

  function lineErrors(line: BomLineInput): LineErrors {
    const errors = allErrors(line);
    if (checkAll.value) return errors;
    const seen = touched.get(line);
    return Object.fromEntries(
      // 其他格子都填对了才会有 dialog 这一项，这时应当马上提示
      Object.entries(errors).filter(([field]) => field === 'dialog' || seen?.has(field as LineField))
    ) as LineErrors;
  }

  function touchLine(line: BomLineInput, field: LineField) {
    if (!touched.has(line)) touched.set(line, new Set());
    touched.get(line)!.add(field);
  }

  return {
    lineErrors,
    touchLine,
    isTouched: (line: BomLineInput) => checkAll.value || touched.has(line),
    countErrors: (section: BomSectionInput, line: BomLineInput) => Object.keys(sectionErrors(section, line)).length,
    showLineErrors: () => {
      checkAll.value = true;
    }
  };
}

export type LineErrorState = ReturnType<typeof useLineErrors>;
