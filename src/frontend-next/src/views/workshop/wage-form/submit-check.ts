import { isPlainWageMoney } from '@/utils/wageMoney';
import type { WageSchemeLineInput } from '@/types/workshopReporting';
import type { SchemeScope } from './use-scheme-scope';

/** 提交前按固定顺序检查，返回第一条问题；没有问题返回空字符串 */
export function scopeProblem(scope: SchemeScope): string {
  const { form, context, isMetalWorkshop } = scope;
  const metal = isMetalWorkshop.value;
  if (!scope.scheduleProduct.value) return '请选择生产任务单。';
  if (context.value?.task_member_ids?.length === 0) {
    return '当前工艺没有可新建工价的排产产品，请查看已有工价或核对排产。';
  }
  if (!form.workshopId) return '请选择车间。';
  if (!form.craftIds.length) return '至少选择一项工艺。';
  if (!metal && !form.operationProductName) return '请选择工价方案。';
  if (scope.usesBomName.value && !scope.bomItemsForCraft.value.length) {
    return metal ? '当前产品已确认 BOM 中没有可选的部件、材质和规格。' : '当前产品已确认 BOM 中没有可选的名称和规格。';
  }
  return '';
}

const incomplete = (line: WageSchemeLineInput) =>
  !line.craft_id ||
  !line.operation_id ||
  (line.counting_mode !== 'GROUP' && !line.display_name.trim()) ||
  line.declared_price === '';

const missingBom = (line: WageSchemeLineInput) =>
  line.counting_mode === 'GROUP' ? !line.bom_line_ids?.length : !line.bom_line_id;

const invalidMoney = (line: WageSchemeLineInput) =>
  [line.declared_price, line.previous_price, line.revised_price].some(value => value && !isPlainWageMoney(value));

export function linesProblem(scope: SchemeScope, lines: WageSchemeLineInput[]): string {
  const usesBomName = scope.usesBomName.value;
  if (!lines.length) return '至少填写一条工价明细。';
  if (lines.some(incomplete)) return '请补齐工价明细。';
  if (usesBomName && lines.some(missingBom)) return '裁片或部位必须从当前产品 BOM 中选择。';
  if (scope.isSewingCraft.value && lines.some(line => line.counting_mode !== 'SET')) return '车缝工价必须按套计数。';
  if (lines.some(line => scope.requiredQuantity(line) === null)) {
    return '请选择当前 BOM 中资料齐全的裁片或部位。';
  }
  if (lines.some(invalidMoney)) return '工价金额仅支持普通数字格式，例如 0.5，不能使用科学计数法。';
  if (usesBomName && !scope.isCuttingCraft.value) {
    const allowed = new Set(scope.bomItemsForCraft.value.map(item => item.label));
    if (lines.some(line => !allowed.has(line.display_name))) return '名称 / 部位必须从当前产品 BOM 中选择。';
  }
  return '';
}
