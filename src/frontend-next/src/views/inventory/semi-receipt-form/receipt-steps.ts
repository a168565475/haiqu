import { receiptLineUnit, receiptQuantityError } from '@/composables/useSemiReceiptColors';
import type { GuideStep } from '@/hooks/use-step-guide';
import { validSetCount } from '@/utils/materialIssueQuantities';
import { openedColors } from '@/views/workshop/guide/color-counts';
import {
  isReceived,
  receiptBlockedStep,
  receiptCount,
  receiptPendingStep,
  receiptQuantitySteps,
  receivedText
} from '@/views/workshop/guide/receipt-quantity';
import type { ReceiptGuideRow } from '@/views/workshop/guide/receipt-quantity';
import { lineSpecification } from './color-receipt-view';
import { capacity, missingReason, wholeQuantity } from './metal-receipt-view';
import type { ReceiptRow } from './metal-receipt-view';
import type { useColorReceipt } from './use-color-receipt';
import type { useMetalReceipt } from './use-metal-receipt';

export type MetalReceiptForm = ReturnType<typeof useMetalReceipt>;
export type ColorReceiptForm = ReturnType<typeof useColorReceipt>;

export interface ReceiptGuideState {
  /** 用户正在填或刚填过的那一行 */
  line: number;
  /** 用户说过“好了”或“不用”的步骤 */
  settled: Set<string>;
}

export interface ReceiptGuideActions {
  settle: (key: string) => void;
  applyColors: () => void;
  closeCounts: (key: string) => void;
  changeTask: () => void;
}

export const receiptPhases = ['选任务单', '填数量', '核对提交'];
export const receiptArea = '.semi-receipt-form';
export const countArea = `${receiptArea} .d1-fields`;
const SETS = 'sets';
const REST = 'rest';

const find = (selector: string) => () => document.querySelector(selector);
const submitButton = find(`${receiptArea} .footer-actions .el-button--primary`);

/** 同名的部位要带上规格才分得清 */
function namesOf<Row>(rows: Row[], nameOf: (row: Row) => string, detailOf: (row: Row) => string) {
  const names = rows.map(nameOf);
  return rows.map((row, index) => {
    const repeated = names.filter(name => name === names[index]).length > 1;
    return repeated ? `${names[index]} ${detailOf(row)}` : names[index]!;
  });
}

/** 填一个套数，各部位自动算好 */
function setStep(input: { value: string; error: string; done: boolean; settle: () => void }): GuideStep {
  return {
    key: SETS,
    phase: 1,
    text: input.error ? `套数填得不对：${input.error}。` : '这次交了几套？填一个数，每个部位要入多少会自动算好。',
    tip: input.value ? '填完按回车。' : '填完按回车。不是整套交的，就点下面的按钮。',
    target: find(`${receiptArea} .d1-set-input`),
    done: !input.error && input.done,
    hold: 'typing',
    autoFocus: true,
    action: input.value ? undefined : { label: '不是整套，我一样一样填', run: input.settle }
  };
}

const dateStep = (date: string): GuideStep => ({
  key: 'date',
  phase: 2,
  text: '选收货日期，就是交货那天。',
  target: () => document.querySelector(`${receiptArea} input[aria-label="收货日期"]`)?.closest('.el-date-editor'),
  done: Boolean(date)
});

function metalRows({ rows, overLimit }: MetalReceiptForm): ReceiptGuideRow[] {
  const names = namesOf(
    rows.value,
    row => row.part,
    row => row.spec
  );
  const errorOf = (row: ReceiptRow) => {
    if (wholeQuantity(row.quantity) === null) return '只能填整数，比如 50';
    return overLimit(row) ? `最多 ${receiptCount(capacity(row))} 支` : '';
  };
  return rows.value.map((row, index) => ({
    name: names[index]!,
    unit: '支',
    max: capacity(row),
    value: row.quantity,
    error: errorOf(row)
  }));
}

/** 金工入不了库的原因；领了料、报了工才能入 */
function metalDeadEnd({ error, rows, pageBlockers, futureBlockers }: MetalReceiptForm) {
  const reasons = [error.value, ...pageBlockers.value, ...futureBlockers.value].filter(Boolean);
  if (reasons.length) return [...new Set(reasons)].join('；');
  if (rows.value.some(row => capacity(row) > 0)) return '';
  if (!rows.value.length) return '这张单没有金工要做的管材。';
  const ready = rows.value.filter(row => row.metal_processing.basis_ready);
  if (!ready.length) return [...new Set(rows.value.map(missingReason))].join('；');
  if (ready.every(row => !Number(row.issued))) return '还没领料。先领料，仓库发了料，做完报了工，再来入库。';
  if (ready.every(row => !Number(row.metal_processing.reported_minimum)))
    return '还没报工，或者有工序没报。每道工序都报了，才能入库。';
  return '报了工的都已经入库，或者直接发去加工了。再做好了，先报工，再来入库。';
}

/** 金工入库的每一步，全部由表单当前的内容推出 */
export function metalReceiptSteps(
  form: MetalReceiptForm,
  state: ReceiptGuideState,
  actions: ReceiptGuideActions
): GuideStep[] {
  if (form.pending.value) return [receiptPendingStep(2, submitButton)];
  const reason = metalDeadEnd(form);
  if (reason) return [receiptBlockedStep(reason, actions.changeTask)];
  if (form.dialog.value === 'confirm') {
    return [
      {
        key: 'confirm',
        phase: 2,
        text: '最后看一遍，没错就点「提交申请」。',
        tip: '要改就点「返回修改」。',
        target: find('[data-testid="confirm-receipt"]'),
        done: false
      }
    ];
  }
  const rows = metalRows(form);
  const received = rows.filter(isReceived);
  const settle = () => actions.settle(SETS);
  const sets = setStep({
    value: form.setCount.value,
    error: form.setError.value,
    done: received.length > 0 || state.settled.has(SETS),
    settle
  });
  return [
    ...(form.canFillSets.value ? [sets] : []),
    ...receiptQuantitySteps({
      phase: 1,
      area: receiptArea,
      rows,
      line: state.line,
      restSkipped: state.settled.has(REST),
      skipRest: () => actions.settle(REST)
    }),
    dateStep(form.receiptDate.value),
    {
      key: 'submit',
      phase: 2,
      text: '核对一下，对了就点「提交待入库」。',
      list: received.map(receivedText),
      tip: `收货日期 ${form.receiptDate.value}，一共 ${receiptCount(form.total.value)} 支。`,
      target: submitButton,
      done: false
    }
  ];
}

function colorRows({ entryLines, colors, multi }: ColorReceiptForm): ReceiptGuideRow[] {
  const names = namesOf(
    entryLines.value,
    row => [multi.value && colors.value.get(row.productId), row.attributes.part_name].filter(Boolean).join(' '),
    lineSpecification
  );
  return entryLines.value.map((row, index) => ({
    name: names[index]!,
    unit: receiptLineUnit(row),
    max: Number(row.can_receive),
    value: String(row.quantity),
    error: receiptQuantityError(row)
  }));
}

/** 裁片、车缝入不了库的原因 */
function colorDeadEnd({ ids, drafts, error, loading, previewReady, colorOptions, isCutting }: ColorReceiptForm) {
  if (!ids.value.length || loading.value) return '';
  if (!previewReady.value) return error.value;
  const left = drafts.value.some(draft => draft.preview.lines.some(line => Number(line.can_receive) > 0));
  if (left) return '';
  if (colorOptions.value.length > 1) return '选的颜色都入过库了。换别的颜色，或者换一张单。';
  return `这张单的${isCutting ? '裁片' : '部位'}都入过库了，不用再入。`;
}

function choosingSteps(form: ColorReceiptForm, actions: ReceiptGuideActions): GuideStep[] {
  const { colorOptions, picking, ids, changed, isCutting, pieceDraft, pickedPieceCount, entryLines } = form;
  const colorCount = picking.value.length;
  const pieceCount = pickedPieceCount.value;
  const colors: GuideStep = {
    key: 'colors',
    phase: 1,
    text: '先选这次交的是哪几种颜色。',
    tip: `可以选好几种，已选 ${colorCount} 种。`,
    target: () => document.querySelector(`${countArea} input[aria-label="入库颜色"]`)?.closest('.el-select'),
    done: ids.value.length > 0 && !changed.value,
    hold: 'choosing',
    action: colorCount ? { label: '选好了', run: actions.applyColors } : undefined
  };
  const pieces: GuideStep = pieceDraft.value
    ? {
        key: 'pieces',
        phase: 1,
        text: '这次交了哪几样裁片？点一下就选上，可以选好几样。',
        tip: `已选 ${pieceCount} 样。${pieceCount ? '' : '没交的不要选。'}`,
        target: find(`${receiptArea} .print-piece-list`),
        done: false,
        action: pieceCount ? { label: '都选好了', run: form.applyPieces } : undefined
      }
    : {
        key: 'open-pieces',
        phase: 1,
        text: '点「选择裁片」，选这次交的是哪几样。',
        target: find('[data-testid="pick-pieces"]'),
        done: entryLines.value.length > 0
      };
  return [...(colorOptions.value.length > 1 ? [colors] : []), ...(isCutting ? [pieces] : [])];
}

/** 几种颜色时点开浮层，一种颜色填一个套数 */
function colorCountStep(form: ColorReceiptForm, state: ReceiptGuideState, actions: ReceiptGuideActions): GuideStep {
  const counts = Object.entries(form.counts.value)
    .filter(([id]) => !form.disabledIds.value.has(id))
    .map(([, count]) => count);
  const some = counts.some(validSetCount);
  return {
    key: SETS,
    phase: 1,
    text: '这次每种颜色交了几套？点这里，一种一种填。',
    tip: '填好后，每个部位要入多少会自动算好。',
    target: () => openedColors(countArea) ?? document.querySelector(`${countArea} .color-count-trigger`),
    done: !counts.length || counts.every(validSetCount) || state.settled.has(SETS),
    hold: 'choosing',
    action: some
      ? { label: '填好了', run: () => actions.closeCounts(SETS) }
      : { label: '不是整套，我一样一样填', run: () => actions.closeCounts(SETS) }
  };
}

/** 裁片、车缝入库的每一步，全部由表单当前的内容推出 */
export function colorReceiptSteps(
  form: ColorReceiptForm,
  state: ReceiptGuideState,
  actions: ReceiptGuideActions
): GuideStep[] {
  if (form.pending.value) return [receiptPendingStep(2, submitButton)];
  const reason = colorDeadEnd(form);
  if (reason) return [receiptBlockedStep(reason, actions.changeTask)];
  const choosing = choosingSteps(form, actions);
  if (choosing.some(step => !step.done)) return choosing;

  const rows = colorRows(form);
  const received = rows.filter(isReceived);
  const [draft] = form.drafts.value;
  const single = setStep({
    value: draft?.setCount ?? '',
    error: draft?.setError ?? '',
    done: received.length > 0 || state.settled.has(SETS),
    settle: () => actions.settle(SETS)
  });
  const sets = form.multi.value ? [colorCountStep(form, state, actions)] : [single].filter(() => draft?.canFillSets);
  return [
    ...choosing,
    ...sets,
    ...receiptQuantitySteps({
      phase: 1,
      area: receiptArea,
      rows,
      line: state.line,
      restSkipped: state.settled.has(REST),
      skipRest: () => actions.settle(REST)
    }),
    dateStep(form.receiptDate.value),
    {
      key: 'submit',
      phase: 2,
      text: '核对一下，对了就点「提交待入库」。',
      list: received.map(receivedText),
      tip: form.error.value || `收货日期 ${form.receiptDate.value}，一共 ${form.quantityTotal.value}。`,
      target: submitButton,
      done: false
    }
  ];
}
