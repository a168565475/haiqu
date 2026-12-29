import type { GuideStep } from '@/hooks/use-step-guide';
import type { GuideContext } from '@/components/guide/guide-context';
import { find, inputBox, selectBox, windowButton } from '@/components/guide/guide-targets';
import { blockedStep, pendingStep } from '@/components/guide/quantity-steps';
import { fromRow, tableRows } from '@/components/guide/table-rows';
import type { CreateCraft } from '../order-list/create-docs';

/** 计划明细里的一行，按页面上的先后 */
export interface PlanGuideRow {
  name: string;
  unit: string;
  quantity: number;
  factory: string;
  /** 回货日期没填，或早于发出日期 */
  dateIssue: '' | 'missing' | 'early';
  /** 单价按什么算：㎡、支、片…… */
  per: string;
  /** 按㎡算，可是 BOM 里没有喷塑面积 */
  areaMissing: boolean;
  price: string;
  priceIssue: string;
}

/** 填写页当前的内容，步骤全部由它推出 */
export interface PlanGuideState {
  kind: CreateCraft;
  /** 正在填的是哪张表 */
  area: string;
  submitText: string;
  pending: boolean;
  hasTask: boolean;
  /** 选了几款，这张任务单一共能选几款 */
  chosen: number;
  available: number;
  /** 选的产品现在开不了单的原因 */
  blocked: string;
  /** 正在选要丝印的裁片 */
  picking: boolean;
  rows: PlanGuideRow[];
  /** 能不能一次给所有行选同一家加工厂 */
  sharedFactory: boolean;
  feesDeferred: boolean;
  sendDate: string;
  confirming: boolean;
  /** 还不能保存的原因 */
  issue: string;
}

export const planPhases = ['选任务单和产品', '填加工厂和单价', '核对保存'];
export const planArea = '.plan-frame';
/** 喷塑几款一起外发时，填的是上面这张合计表 */
export const powderArea = '.powder-grid';

const SOURCE = '.source-fields';
const TOOLBAR = '.plan-defaults';
const PRODUCTS = 'products';
const PARTS = 'parts';
const saveButton = find('.plan-footer .el-button--primary');
const pickButton = () =>
  [...document.querySelectorAll(`${TOOLBAR} button`)].find(button => button.textContent?.includes('选择裁片'));
/** 表里第几行的某一格 */
const cell = (area: string, index: number, selector: string) => () => tableRows(area)[index]?.querySelector(selector);
const pricingBox = (area: string, index: number) => () =>
  tableRows(area)[index]?.querySelector('input[aria-label$="计价方式"]')?.closest('.el-select');
/** 部位带出来以后怎么问 */
const PART_TEXT = {
  POWDER_COATING: '哪几个部位送去喷塑？不送的把数量清掉。',
  SEWING: '哪几个部位送出去车缝？不送的把勾去掉。'
};

function sourceSteps(state: PlanGuideState, guide: GuideContext): GuideStep[] {
  const { hasTask, chosen, available } = state;
  return [
    {
      key: 'task',
      phase: 0,
      text: '给哪张生产任务单开单？',
      tip: '打几位单号就能找。',
      target: selectBox('生产任务单', SOURCE),
      done: hasTask
    },
    {
      key: PRODUCTS,
      phase: 0,
      text: chosen ? `这张单有 ${available} 款能开，选了 ${chosen} 款。` : '开哪几款？',
      tip: '一起送出去的都选上，开成一张单。',
      target: selectBox('产品', SOURCE),
      done: chosen > 0 && (chosen >= available || guide.settled.has(PRODUCTS)),
      hold: 'choosing',
      action: chosen ? { label: '就这些', run: () => guide.settle(PRODUCTS) } : undefined
    }
  ];
}

/** 丝印先挑裁片；车缝、喷塑的部位都带出来了，不送的去掉 */
function partStep(state: PlanGuideState, guide: GuideContext): GuideStep {
  const some = state.rows.some(row => row.quantity > 0);
  if (state.kind === 'SCREEN_PRINTING') {
    return {
      key: PARTS,
      phase: 1,
      text: state.picking ? '哪几块裁片要丝印？选好点「确定」。' : '点「选择裁片」，选要丝印的。',
      target: state.picking ? find('.print-piece-picker') : pickButton,
      done: some && !state.picking
    };
  }
  return {
    key: PARTS,
    phase: 1,
    text: PART_TEXT[state.kind],
    tip: '数量是按 BOM 带出来的，不对就直接改。',
    target: find(state.area),
    done: some && guide.settled.has(PARTS),
    action: some ? { label: '对的', run: () => guide.settle(PARTS) } : undefined
  };
}

function termSteps(state: PlanGuideState, guide: GuideContext): GuideStep[] {
  const rows = state.rows.map((row, index) => ({ row, index })).filter(({ row }) => row.quantity > 0);
  const noFactory = rows.filter(({ row }) => !row.factory);
  // 一家都没选时一次选好；已经一行一行选了，就接着指下一行
  const together = state.sharedFactory && noFactory.length === rows.length;
  const badDate = rows.find(({ row }) => row.dateIssue);
  return [
    {
      key: together ? 'factory' : `factory:${noFactory[0]?.index}`,
      phase: 1,
      text: together || !noFactory[0] ? '送去哪家加工厂？' : `「${noFactory[0].row.name}」送去哪家加工厂？`,
      tip: together && rows.length > 1 ? '不是同一家的，在表里一行一行选。' : undefined,
      target: together ? selectBox('统一加工厂', TOOLBAR) : cell(state.area, noFactory[0]?.index ?? 0, '.el-select'),
      done: !noFactory.length
    },
    {
      key: 'date',
      phase: 1,
      text: badDate?.row.dateIssue === 'early' ? '回货日期比发出日期还早，改一下。' : '哪天送回来？',
      target: inputBox('统一预计回货日期', TOOLBAR),
      done: !badDate
    },
    ...(state.feesDeferred
      ? []
      : fromRow(
          rows,
          Math.max(
            rows.findIndex(({ index }) => index === guide.line),
            0
          )
        ).flatMap(({ row, index }) => priceSteps(state, row, index)))
  ];
}

function priceSteps({ area, kind }: PlanGuideState, row: PlanGuideRow, index: number): GuideStep[] {
  const pricing: GuideStep = {
    key: `per:${index}`,
    phase: 1,
    text: `「${row.name}」没有喷塑面积，计价方式改成「按支」。`,
    target: pricingBox(area, index),
    done: !row.areaMissing
  };
  const wrong = row.price.trim() && row.priceIssue;
  const switchable = kind === 'POWDER_COATING' ? `不是按${row.per}算的，先改左边的计价方式。` : '';
  return [
    ...(row.areaMissing ? [pricing] : []),
    {
      key: `price:${index}`,
      phase: 1,
      text: `「${row.name}」加工费多少钱一${row.per}？`,
      tip: wrong ? '只能填数字，最多两位小数。' : `${switchable}填完按回车。`,
      target: cell(area, index, '.line-price'),
      done: !row.priceIssue,
      hold: 'typing',
      autoFocus: true
    }
  ];
}

/** 开喷塑、车缝、丝印外发单的每一步 */
export function planSteps(state: PlanGuideState, guide: GuideContext): GuideStep[] {
  if (state.pending) return [pendingStep(2, saveButton)];
  const { issue } = state;
  const lines = state.rows.filter(row => row.quantity > 0);
  return [
    ...sourceSteps(state, guide),
    ...(state.blocked ? [blockedStep('选的这款现在开不了单。', state.blocked, guide.changeDoc)] : []),
    partStep(state, guide),
    ...termSteps(state, guide),
    {
      key: 'save',
      phase: 2,
      text: issue ? '还差一点才能保存。' : `核对一下，对了就点「${state.submitText}」。`,
      list: issue
        ? undefined
        : lines.map(row =>
            [
              `${row.name}：${row.quantity.toLocaleString('zh-CN')} ${row.unit}`,
              row.factory,
              state.feesDeferred ? '' : `${row.price} 元/${row.per}`
            ]
              .filter(Boolean)
              .join('，')
          ),
      tip: issue || `计划 ${state.sendDate} 发出，不是这天就在上面改。`,
      target: saveButton,
      done: state.confirming
    },
    {
      key: 'confirm',
      phase: 2,
      text: '再看一遍，没错就点「确认保存」。',
      target: windowButton('.confirm-facts'),
      done: false
    }
  ];
}
