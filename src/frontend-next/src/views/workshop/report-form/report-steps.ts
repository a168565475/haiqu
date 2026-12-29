import type { GuideStep } from '@/hooks/use-step-guide';
import { formatWageMoney } from '@/utils/wageMoney';
import type { WageSchemeLine } from '@/types/workshopReporting';
import { labelled } from '@/components/guide/guide-targets';
import { fromRow, tableRows } from '@/components/guide/table-rows';
import { quantityText } from '../report-list/report-format';
import { countUnit, isBlankOrZeroQuantity, isPositiveInteger } from './report-rows';
import type { ReportRow } from './report-rows';
import type { ReportForm } from './use-report-form';

export interface ReportGuideState {
  /** 用户正在填或刚填过的那一行 */
  line: number;
  /** 用户已说明其余工序没做 */
  restSkipped: boolean;
  /** 改原来的报工时，用户说已经改好了 */
  corrected: boolean;
}

export interface ReportGuideActions {
  release: () => void;
  closeQuantities: () => void;
  skipRest: () => void;
  corrected: () => void;
  changeTask: () => void;
}

export const reportPhases = (isEdit: boolean) =>
  isEdit ? ['改错的地方', '核对保存'] : ['选任务单', '填谁做了多少', '核对提交'];
export const reportTable = '.wr-work-report-table';

const field = (label: string) => () =>
  document.querySelector(`[data-testid="report-scope"] input${labelled(label)}`)?.closest('.el-select');
const cell = (index: number, selector: string) => () => tableRows(reportTable)[index]?.querySelector(selector);

/** 部位和工序；装配等车间两者同名，只说一次 */
const lineName = (line?: WageSchemeLine) =>
  [...new Set([line?.display_name, line?.cutting_length_mm && `${line.cutting_length_mm}mm`, line?.operation_name])]
    .filter(Boolean)
    .join(' · ') || '这道工序';
const isStarted = (row: ReportRow) => row.entries.some(entry => entry.quantity.trim() !== '');
const isFilled = (row: ReportRow) =>
  row.entries.some(isPositiveInteger) &&
  row.entries.every(entry => isBlankOrZeroQuantity(entry) || isPositiveInteger(entry));

function scopeSteps({ form }: ReportForm): GuideStep[] {
  return [
    {
      key: 'product',
      phase: 0,
      text: '先选要报工的产品。',
      tip: '可以直接打产品编号或名字找。',
      target: field('所属产品'),
      done: Boolean(form.scheduleProductId)
    },
    { key: 'workshop', phase: 0, text: '选你的车间。', target: field('所属车间'), done: Boolean(form.workshopId) },
    { key: 'craft', phase: 0, text: '选工艺。', target: field('所属工艺'), done: Boolean(form.craftId) }
  ];
}

/** 这张单报不了工的原因；能报时为空 */
function deadEnd(report: ReportForm) {
  if (report.priceError.value) return `${report.priceError.value}工价定好、厂长批准以后，才能报工。`;
  const rows = report.reportRows.value;
  const finished = rows.every(row => report.remainingQuantity(row.scheme_line_id) <= 0);
  return rows.length && finished ? '这张单的活都报完了，不用再报。' : '';
}

interface RowView {
  row: ReportRow;
  index: number;
  name: string;
  skipped: boolean;
  hint: string;
  skip?: GuideStep['action'];
}

function employeeStep({ row, index, name, skipped, hint, skip }: RowView, release: () => void): GuideStep {
  const count = row.employeeIds.length;
  const base = {
    key: `employee:${index}`,
    phase: 1,
    target: () => cell(index, '[aria-label="选择报工员工"]')()?.closest('.el-select')
  };
  if (!row.multiple)
    return { ...base, text: `「${name}」是谁做的？选他的名字。`, tip: hint, done: skipped || count > 0, action: skip };
  return {
    ...base,
    text: `「${name}」是谁做的？几个人一起做的，就都选上。`,
    tip: count ? `可以选好几个人，已选 ${count} 人。` : `可以选好几个人。${hint}`,
    done: skipped || count > 0,
    hold: 'choosing',
    action: count ? { label: '选好了', run: release } : skip
  };
}

function quantityStep(report: ReportForm, view: RowView, closeQuantities: () => void): GuideStep {
  const { row, index, name, skipped, hint, skip } = view;
  const unit = countUnit(row.line);
  const over = report.overReportMessage(row);
  const wrong =
    isStarted(row) && !over && row.entries.some(entry => !isBlankOrZeroQuantity(entry) && !isPositiveInteger(entry));
  const left = `最多还能报 ${quantityText(report.remainingQuantity(row.scheme_line_id))} ${unit}。`;
  const people = row.employeeIds.map(report.employeeName);
  const several = row.entries.length > 1;
  const base = { key: `quantity:${index}`, phase: 1, done: skipped || (isFilled(row) && !over) };
  const problem = over ? `报多了：${over}。` : wrong && `${unit === '套' ? '套数' : '次数'}只能填整数，比如 50。`;
  if (several) {
    return {
      ...base,
      text: problem || `「${name}」这 ${people.length} 个人各做了多少${unit}？点这里，一个一个填。`,
      tip: `${left}${hint}`,
      // 点开后要填的地方是浮层
      target: () =>
        document.getElementById(`wr-report-quantities-${row.key}`) ?? cell(index, '[data-testid="quantity-cell"]')(),
      hold: 'choosing',
      action: isFilled(row) && !over ? { label: '填好了', run: closeQuantities } : skip
    };
  }
  return {
    ...base,
    text: problem || `${people[0] ?? ''}做「${name}」，做了多少${unit}？`,
    tip: `${left}填完按回车。${hint}`,
    target: cell(index, '[data-testid="quantity-cell"]'),
    hold: 'typing',
    autoFocus: true,
    action: skip
  };
}

function rowSteps(report: ReportForm, state: ReportGuideState, actions: ReportGuideActions): GuideStep[] {
  const rows = report.reportRows.value;
  const anyFilled = rows.some(isFilled);

  function stepsOf(row: ReportRow, index: number): GuideStep[] {
    const started = isStarted(row);
    const finished = report.remainingQuantity(row.scheme_line_id) <= 0;
    const view: RowView = {
      row,
      index,
      name: lineName(row.line),
      // 没填数量的工序提交时会略过；已经报满的不再问
      skipped: !started && (state.restSkipped || finished),
      hint: !started && rows.length > 1 ? '这道没做就空着，直接点做了的那一行。' : '',
      skip: !started && anyFilled ? { label: '其余的没做，去提交', run: actions.skipRest } : undefined
    };
    return [employeeStep(view, actions.release), quantityStep(report, view, actions.closeQuantities)];
  }

  return fromRow(
    rows.map((row, index) => ({ row, index })),
    state.line
  ).flatMap(({ row, index }) => stepsOf(row, index));
}

function submitStep(report: ReportForm): GuideStep {
  const base = {
    key: 'submit',
    phase: 2,
    target: () => document.querySelector('.wr-report-actions .el-button--primary'),
    done: false
  };
  const problem = report.submitProblem();
  if (problem) return { ...base, text: '还差一点才能提交。', tip: problem };
  return {
    ...base,
    text: `核对一下，对了就点「${report.isEdit.value ? '保存修改' : '提交报工'}」。`,
    list: report.filledLines().map(entry => {
      const line = report.schemeLine(entry.scheme_line_id);
      const where = entry.production_line ? `（${entry.production_line} 线）` : '';
      return `${report.employeeName(entry.workshop_employee_id)}${where} · ${lineName(line)}：${entry.quantity} ${countUnit(line)}`;
    }),
    tip: `生产日期 ${report.form.productionDate}，工费一共 ${formatWageMoney(report.total.value)}。${report.isEdit.value ? '保存' : '提交'}后马上算数，不用审批。`
  };
}

/** 改已经交过的报工：原来填的都在，只改错的地方 */
function editSteps(report: ReportForm, { corrected }: ReportGuideState, actions: ReportGuideActions): GuideStep[] {
  return [
    {
      key: 'correct',
      phase: 0,
      text: '原来报的都在表里，哪里错了就改哪里。',
      tip: '人选错了换人，数量错了改数字，这道没做就把数量清空。改好了点「改好了」。',
      target: () => document.querySelector(reportTable),
      done: corrected,
      action: { label: '改好了', run: actions.corrected }
    },
    { ...submitStep(report), phase: 1 }
  ];
}

/** 报工的每一步，全部由表单当前的内容推出 */
export function reportSteps(report: ReportForm, state: ReportGuideState, actions: ReportGuideActions): GuideStep[] {
  if (report.isEdit.value) return editSteps(report, state, actions);
  const scope = scopeSteps(report);
  if (scope.some(step => !step.done)) return scope;
  const reason = deadEnd(report);
  if (reason) {
    const action = { label: '换一张单', run: actions.changeTask };
    return [{ key: 'blocked', phase: 0, text: '这张单现在不能报工。', tip: reason, done: false, action }];
  }
  const line: GuideStep = {
    key: 'assembly-line',
    phase: 1,
    text: '在哪条装配线做的？这里选一次，整张单都跟着变。',
    tip: '有人在别的线，后面可以单独改。',
    target: () => document.querySelector('[data-testid="assembly-line-header"] .el-select'),
    done: !report.isAssembly.value || report.form.lines.every(entry => entry.production_line)
  };
  return [line, ...rowSteps(report, state, actions), submitStep(report)];
}
