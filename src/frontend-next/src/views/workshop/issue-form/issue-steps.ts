import type { GuideStep } from '@/hooks/use-step-guide';
import {
  assemblySection,
  isRawIssuePipe,
  issueLineQuantityText,
  issueQuantityError,
  issueQuantityUnit,
  issueSelectedQuantityError,
  validSetCount
} from '@/utils/materialIssueQuantities';
import { decimalUnits } from '@/utils/outsourcingQuantities';
import type { MaterialRequirement } from '@/types/materialIssue';
import { openedColors } from '@/components/guide/color-counts';
import { labelled } from '@/components/guide/guide-targets';
import { fromRow, tableRows } from '@/components/guide/table-rows';
import { specificationValue } from '../material-issues/materialIssueDisplay';
import { omittedQuantity } from './issue-lines';
import type { IssueForm } from './use-issue-form';

type PickerType = 'RAW' | 'SEMI';

/** 领料明细表公开的选料窗口状态 */
export interface MaterialPicker {
  visible: boolean;
  picker: PickerType;
  draftSelectedIds: Set<string>;
  draftColors: string[];
  sewingColors: boolean;
}

export interface IssueGuideState {
  /** 用户正在填或刚填过的那一行 */
  line: number;
  /** 用户说过“好了”或“不用”的步骤 */
  settled: Set<string>;
}

export interface IssueGuideActions {
  release: () => void;
  settle: (key: string) => void;
  closeColors: (key: string, area: string) => void;
  takeDirect: (rows: MaterialRequirement[]) => void;
  changeTask: () => void;
}

/** 算步骤要用到的全部内容 */
export interface IssueGuideInput {
  issue: IssueForm;
  picker: MaterialPicker | null;
  state: IssueGuideState;
  actions: IssueGuideActions;
}

export const issuePhases = (editing: boolean) =>
  editing ? ['改错的地方', '核对提交'] : ['选任务单', '选材料', '填数量', '核对提交'];
export const issueTables = '.issue-partitions';

const find = (selector: string) => () => document.querySelector(selector);
// 展开的选项列表也带同样的名称，只认输入框
const select = (label: string) => () => document.querySelector(`input${labelled(label)}`)?.closest('.el-select');
const pickerButton = () =>
  document
    .querySelector('.selector-content')
    ?.closest('.app-window-dialog')
    ?.querySelector('.el-dialog__footer .el-button--primary');

const typeLabel = ({ taskSewing }: IssueForm, type: PickerType) => {
  if (type === 'RAW') return taskSewing.value ? '辅料' : '原材料';
  return taskSewing.value ? '裁片' : '半成品';
};
const above0 = (value: string | null | undefined) => (decimalUnits(String(value ?? '0')) || 0n) > 0n;
const hasStock = (row: MaterialRequirement) => [row.available_stock, row.direct_available_quantity].some(above0);
/** 现在就能领到的 */
const canTake = (row: MaterialRequirement) => [row.max_issue_quantity, row.direct_available_quantity].some(above0);
/** 选料窗口里会列出来的：金工原材料只列管材，没有半成品区的车间不列半成品 */
const isListed = (issue: IssueForm, row: MaterialRequirement) =>
  row.line_type === 'RAW' ? !issue.pipeInRoots.value || isRawIssuePipe(row) : issue.showSemiPartition.value;

const rowName = (row: MaterialRequirement) => {
  const spec = specificationValue(row, true);
  return spec && spec !== '—' ? `${row.material_name} ${spec}` : row.material_name;
};

/** 气泡里最多列这么多样 */
const MOST_NAMES = 6;
const shorten = (names: string[], rest: string) =>
  names.length > MOST_NAMES ? [...names.slice(0, MOST_NAMES), `还有 ${names.length - MOST_NAMES} 样${rest}`] : names;
/** 哪几样有货、哪几样没货，拣短的说；表格列多时不用横着找 */
function stockHint(issue: IssueForm, type: PickerType) {
  const rows = issue.requirements.value.filter(row => row.line_type === type && isListed(issue, row));
  const stocked = rows.filter(canTake);
  const lacking = rows.filter(row => !canTake(row));
  if (!stocked.length) return { list: [], tip: `${typeLabel(issue, type)}现在都没货。` };
  if (!lacking.length) return { list: [], tip: '这些都有货。' };
  if (lacking.length < stocked.length) {
    const names = lacking.map(row => `${rowName(row)}：没货`);
    return { list: shorten(names, '也没货'), tip: '上面这些现在没货，先别选。' };
  }
  const names = stocked.map(row => {
    const direct = !above0(row.max_issue_quantity);
    const amount = direct ? row.direct_available_quantity : row.max_issue_quantity;
    const inRoots = issue.pipeInRoots.value;
    const quantity = `${issueLineQuantityText(amount, row, inRoots)} ${issueQuantityUnit(row, inRoots)}`;
    return `${rowName(row)}：${direct ? '裁剪车间有' : '仓库有'} ${quantity}`;
  });
  return { list: shorten(names, '也有货'), tip: '只有上面这些有货，别的先别选。' };
}

function colorStep(issue: IssueForm, picker: MaterialPicker, actions: IssueGuideActions): GuideStep | undefined {
  const count = picker.draftColors.length;
  const base = { key: 'color', phase: 1, hold: 'choosing' as const, done: count > 0 };
  const chosen = count ? { label: '选好了', run: actions.release } : undefined;
  if (picker.sewingColors) {
    return {
      ...base,
      text: '先选这次做哪几种颜色。',
      tip: `可以选好几种，已选 ${count} 种。`,
      target: select('领料产品颜色'),
      action: chosen
    };
  }
  if (!issue.taskAssembly.value || picker.picker !== 'SEMI') return undefined;
  const parts = issue.requirements.value.filter(
    row => row.line_type === 'SEMI' && assemblySection(row) === 'SEWN_PART'
  );
  if (new Set(parts.map(row => row.product_color_option?.id)).size < 2) return undefined;
  return {
    ...base,
    text: '要领车缝部位，先选产品颜色。',
    tip: `可以选好几种，已选 ${count} 种。`,
    target: select('车缝部位产品颜色'),
    action: chosen ?? { label: '不领车缝部位', run: () => actions.settle('color') }
  };
}

/** 选料窗口里的步骤 */
function pickerSteps({ issue, state, actions }: IssueGuideInput, picker: MaterialPicker): GuideStep[] {
  const { picker: type } = picker;
  const total = picker.draftSelectedIds.size;
  // 辅料和裁片在同一个窗口里选，各算各的
  const count = issue.requirements.value.filter(
    row => row.line_type === type && picker.draftSelectedIds.has(row.requirement_id)
  ).length;
  const label = typeLabel(issue, type);
  const both = issue.taskSewing.value || issue.taskAssembly.value;
  const steps: GuideStep[] = [];
  const color = colorStep(issue, picker, actions);
  if (color) steps.push({ ...color, done: color.done || state.settled.has('color') });

  const settle = () => actions.settle(`pick:${type}`);
  const stock = stockHint(issue, type);
  const skip = both ? { label: `不领${label}`, run: settle } : undefined;
  steps.push({
    key: `pick:${type}`,
    phase: 1,
    text: `这次要领哪几样${label}？点一下那一行就选上，可以选好几样。`,
    list: stock.list,
    tip: `已选 ${count} 样。${stock.tip}`,
    target: find(
      type === 'SEMI' && issue.taskAssembly.value ? '.selector-content' : '.selector-content .candidate-table'
    ),
    done: state.settled.has(`pick:${type}`),
    action: count ? { label: '都选好了', run: settle } : skip
  });

  const semiLeft = issue.requirements.value.some(row => row.line_type === 'SEMI' && hasStock(row));
  if (issue.taskAssembly.value && type === 'RAW' && semiLeft) {
    steps.push({
      key: 'switch-semi',
      phase: 1,
      text: '半成品也在这里领。点「半成品」接着选。',
      target: () => document.querySelectorAll('.selector-filters [aria-label="领料类别"] .el-radio-button')[1],
      done: state.settled.has('pick:SEMI'),
      action: { label: '不领半成品', run: () => actions.settle('pick:SEMI') }
    });
  }
  const button = type === 'SEMI' ? '加入本次领料' : '完成选择';
  steps.push({
    key: `finish:${type}`,
    phase: 1,
    text: total ? `一共选了 ${total} 样，点「${button}」。` : `没有选东西，点「${button}」接着往下走。`,
    target: pickerButton,
    done: false
  });
  return steps;
}

interface SetCountArea {
  key: string;
  /** 输入框所在的区 */
  area: string;
  rows: MaterialRequirement[];
  /** 已填的数；分颜色时一色一个 */
  counts: string[];
  name: string;
}

/** 按订单填一个数，材料自动算好；分颜色的点开逐色填 */
function setCountSteps(issue: IssueForm, state: IssueGuideState, actions: IssueGuideActions): GuideStep[] {
  if (!issue.useReferenceSets.value) return [];
  const { selected, selectedRows, sewingCounts, assembly, taskAssembly, taskSewing, referenceSets } = issue;
  const filled = (rows: MaterialRequirement[]) => rows.every(row => !omittedQuantity(selected[row.requirement_id]));
  const ofType = (type: PickerType) => selectedRows.value.filter(row => row.line_type === type);
  const ofSection = (section: string) =>
    ofType('SEMI').filter(row => taskAssembly.value && assemblySection(row) === section);

  function step({ key, area, rows, counts, name }: SetCountArea): GuideStep[] {
    if (!rows.length || !counts.length) return [];
    const settled = `sets:${key}`;
    const several = counts.length > 1;
    const enough = counts.every(validSetCount) || (several && counts.some(validSetCount) && state.settled.has(settled));
    const fieldTarget = find(`${area} .reference-set-field`);
    const some = counts.some(validSetCount);
    return [
      {
        key: settled,
        phase: 2,
        text: several
          ? `这次每种颜色做多少？点这里，一种一种填。`
          : `这次做多少？填一个数，${name}要领多少会自动算好。`,
        tip: several ? `填好后，${name}要领多少会自动算好。` : '填完按回车。',
        target: several ? () => openedColors(area) ?? fieldTarget() : fieldTarget,
        done: enough || filled(rows) || state.settled.has(settled),
        hold: several ? 'choosing' : 'typing',
        autoFocus: !several,
        action:
          several && some
            ? { label: '填好了', run: () => actions.closeColors(settled, area) }
            : { label: '不用它算，我自己填', run: () => actions.settle(settled) }
      }
    ];
  }

  const raw = '[data-testid="raw-partition"]';
  const semi = '[data-testid="semi-partition"]';
  const single = [referenceSets.value ? String(referenceSets.value) : issue.referenceSetInput.value];
  if (taskAssembly.value) {
    const pipe = `${semi} [data-section="PIPE"]`;
    const sewn = `${semi} [data-section="SEWN_PART"]`;
    return [
      ...step({ key: 'raw', area: raw, rows: assembly.raw, counts: single, name: '原材料' }),
      ...step({ key: 'pipe', area: pipe, rows: ofSection('PIPE'), counts: [assembly.pipe], name: '管材' }),
      ...step({
        key: 'sewn',
        area: sewn,
        rows: ofSection('SEWN_PART'),
        counts: Object.values(assembly.sewingCounts),
        name: '车缝部位'
      })
    ];
  }
  const byColor = taskSewing.value && selectedRows.value.some(row => row.product_color_options?.length);
  if (!byColor) return step({ key: 'raw', area: raw, rows: selectedRows.value, counts: single, name: '材料' });
  return [
    ...step({ key: 'raw', area: raw, rows: ofType('RAW'), counts: Object.values(sewingCounts.RAW), name: '辅料' }),
    ...step({ key: 'semi', area: semi, rows: ofType('SEMI'), counts: Object.values(sewingCounts.SEMI), name: '裁片' })
  ];
}

/** 表格里从上到下的明细行 */
function shownRows(issue: IssueForm) {
  const rows = issue.selectedRows.value;
  const semi = rows.filter(row => row.line_type === 'SEMI');
  const sections = issue.taskAssembly.value ? ['PIPE', 'SEWN_PART', 'OTHER'] : [''];
  return [
    ...rows.filter(row => row.line_type === 'RAW'),
    ...sections.flatMap(section => semi.filter(row => !section || assemblySection(row) === section))
  ];
}

/** 仓库没货、裁剪车间有现成的，要把来源改成车间直交才能领 */
function sourceStep(issue: IssueForm, actions: IssueGuideActions): GuideStep {
  const rows = shownRows(issue);
  const direct = rows.filter(
    row =>
      row.source_kind !== 'CUTTING_DIRECT' && !above0(row.max_issue_quantity) && above0(row.direct_available_quantity)
  );
  return {
    key: 'source',
    phase: 2,
    text: `有 ${direct.length} 样仓库没货，但裁剪车间有现成的。`,
    list: shorten(
      direct.map(
        row =>
          `${row.material_name}：裁剪车间有 ${issueLineQuantityText(row.direct_available_quantity, row, false, true)}`
      ),
      '也是'
    ),
    tip: '点下面的按钮，直接从裁剪车间拿。想一样一样改，就改左边的「来源」。',
    target: () => tableRows(issueTables)[rows.indexOf(direct[0]!)]?.querySelector('.el-select'),
    done: !direct.length,
    action: { label: '都从裁剪车间拿', run: () => actions.takeDirect(direct) }
  };
}

function quantitySteps(issue: IssueForm, state: IssueGuideState): GuideStep[] {
  const { selected, useReferenceSets } = issue;
  const rows = shownRows(issue);

  function errorOf(row: MaterialRequirement) {
    const value = selected[row.requirement_id] ?? '';
    if (omittedQuantity(value)) return '';
    return useReferenceSets.value
      ? issueSelectedQuantityError(value, row, rows, selected, false, true)
      : issueQuantityError(value, row, issue.pipeInRoots.value);
  }

  function step(row: MaterialRequirement, index: number): GuideStep {
    const direct = row.source_kind === 'CUTTING_DIRECT';
    const available = (direct ? row.direct_available_quantity : row.max_issue_quantity) ?? '0';
    const empty = !decimalUnits(available);
    const unit = issueQuantityUnit(row, issue.pipeInRoots.value);
    const text = (value: string | null | undefined) =>
      `${issueLineQuantityText(value, row, issue.pipeInRoots.value)} ${unit}`;
    // 和提交前核对超领用同一个剩余需求；算不出来时不说
    const lack = row.product_order_remaining ?? row.component_order_remaining ?? row.order_remaining;
    const need = row.product_order_remaining === null || !lack ? '' : `这张单还差 ${text(lack)}，`;
    const error = errorOf(row);
    const base = {
      key: `quantity:${row.requirement_id}`,
      phase: 2,
      target: () => tableRows(issueTables)[index]?.querySelector('.quantity-input'),
      done: !omittedQuantity(selected[row.requirement_id]) && !error,
      hold: 'typing' as const,
      autoFocus: true
    };
    if (empty) {
      return {
        ...base,
        text: `「${rowName(row)}」仓库现在没货。`,
        tip: '先点右边的「移除」，等到货了再领。',
        autoFocus: false
      };
    }
    return {
      ...base,
      text: error ? `「${rowName(row)}」：${error}` : `「${rowName(row)}」这次领多少${unit}？`,
      tip: `${need}${direct ? '裁剪车间' : '仓库'}最多能给 ${text(available)}。填完按回车。这次不领，就点右边的「移除」。`
    };
  }

  return fromRow(
    rows.map((row, index) => ({ row, index })),
    Math.min(state.line, rows.length)
  ).map(({ row, index }) => step(row, index));
}

function submitStep(issue: IssueForm): GuideStep {
  const base = { key: 'submit', phase: 3, target: find('[data-testid="submit-issue"]'), done: false };
  const problem = issue.validate();
  if (problem) return { ...base, text: '还差一点才能提交。', tip: problem };
  const person = issue.recipients.value.find(item => item.id === issue.form.recipient_workshop_employee_id)?.name;
  return {
    ...base,
    text: '核对一下，对了就点「提交仓库审核」。',
    list: shownRows(issue)
      .filter(row => !omittedQuantity(issue.selected[row.requirement_id]))
      .map(
        row =>
          `${rowName(row)}：${issue.selected[row.requirement_id]} ${issueQuantityUnit(row, issue.pipeInRoots.value)}`
      ),
    tip: `领料人：${person}。提交后仓库会看到这张单，按单发料。`
  };
}

/** 这张单领不了料的原因 */
function deadEnd(issue: IssueForm) {
  const rows = issue.requirements.value.filter(row => isListed(issue, row));
  if (!rows.length) {
    const tip = issue.blockers.value[0]?.detail || 'BOM 里没有这个车间要领的材料。';
    return { text: '这张单现在没有可领的材料。', tip };
  }
  if (rows.some(canTake)) return undefined;
  return { text: '这张单要的材料，仓库现在都没货。', tip: '等仓库收到货、入了库，再来领。' };
}

/** 改退回来的领料单：原来填的都在，只改错的地方 */
function editSteps(issue: IssueForm, state: IssueGuideState, actions: IssueGuideActions): GuideStep[] {
  return [
    {
      key: 'correct',
      phase: 0,
      text: '原来填的都在，哪里错了就改哪里。',
      tip: '数量直接改；少领了哪样，点「选择」再勾上；领料人也能换。改好了点「改好了」。',
      target: find(issueTables),
      done: state.settled.has('corrected'),
      action: { label: '改好了', run: () => actions.settle('corrected') }
    },
    { ...submitStep(issue), phase: 1 }
  ];
}

/** 生产领料的每一步，全部由表单当前的内容推出 */
export function issueSteps(input: IssueGuideInput): GuideStep[] {
  const { issue, picker, state, actions } = input;
  if (issue.overageReview.value) {
    return [
      {
        key: 'overage',
        phase: issue.editing.value ? 1 : 3,
        text: '领的比这张单还需要的多，看看「超出数量」对不对。',
        tip: '确实要多领就点「确认提交」，填错了就点「返回修改」。',
        target: find('.issue-confirm-table'),
        done: false
      }
    ];
  }
  if (issue.editing.value) return editSteps(issue, state, actions);
  const reason = deadEnd(issue);
  if (reason) {
    const action = { label: '换一张单', run: actions.changeTask };
    return [{ key: 'blocked', phase: 0, ...reason, done: false, action }];
  }
  if (picker?.visible) return pickerSteps(input, picker);
  return [
    {
      key: 'open-picker',
      phase: 1,
      text: `点这里，选要领的${issue.taskAssembly.value ? '东西' : typeLabel(issue, 'RAW')}。`,
      target: find('[data-testid="raw-partition"] .raw-actions .el-button'),
      done: issue.selectedRows.value.length > 0
    },
    {
      key: 'recipient',
      phase: 2,
      text: '谁去仓库领料？选他的名字。',
      tip: issue.recipients.value.length ? undefined : '名单里还没有人，请管理员先把员工加到这个车间。',
      target: select('领料人'),
      done: Boolean(issue.form.recipient_workshop_employee_id)
    },
    sourceStep(issue, actions),
    ...setCountSteps(issue, state, actions),
    ...quantitySteps(issue, state),
    submitStep(issue)
  ];
}
