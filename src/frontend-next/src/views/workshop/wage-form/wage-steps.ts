import type { GuideStep } from '@/hooks/use-step-guide';
import { isUnitPrice } from '@/utils/wage-total';
import { fromRow, tableRows } from '@/components/guide/table-rows';
import { linesProblem, partsProblem, scopeProblem } from './submit-check';
import { suggestScheme } from './suggest-scheme';
import type { WageForm } from './use-wage-form';
import type { FormLine } from './wage-line';

export interface WageGuideState {
  /** 用户正在填或刚填过的那一行 */
  line: number;
  /** 用户已说明其余工序不做 */
  restSkipped: boolean;
  /** 被退回的方案，用户说已经照原因改好了 */
  corrected: boolean;
  /** 金工正在给第几根管子选工序；等于管子数时说明都看过了 */
  pipe: number;
}

export interface WageGuideActions {
  release: () => void;
  skipRest: () => void;
  corrected: () => void;
  showPipe: (index: number) => void;
  changeTask: () => void;
}

const find = (selector: string) => () => document.querySelector(selector);
const byTestId = (id: string) => find(`[data-testid="${id}"]`);

export const wageTable = '[data-testid="wage-lines"]';

/** 明细第几行里的某个输入框 */
const cell = (index: number, testIds: string[]) => () => {
  const input = tableRows(wageTable)[index]?.querySelector(testIds.map(id => `[data-testid="${id}"]`).join());
  return input?.closest('.el-input, .el-select');
};

export function wageGuidePhases({ isMetalWorkshop, returnReason, changingApproved }: WageForm) {
  if (changingApproved.value) return ['改工价', '核对提交'];
  if (returnReason.value) return ['照原因改', '核对提交'];
  return ['选任务单', isMetalWorkshop.value ? '选工序' : '选方案', '填工价', '核对提交'];
}

/** 选完单和工艺仍做不下去的原因；还能继续时为空 */
function deadEnd(form: WageForm) {
  const { context, usesBomName, bomItemsForCraft, isMetalWorkshop, metalOperationOptions, canEditOperations } = form;
  const noProduct = context.value?.task_member_ids?.length === 0;
  const noPart = usesBomName.value && !bomItemsForCraft.value.length;
  if (noProduct || noPart) {
    // 方案还没选时，检查会先提示选方案，这里要的是真正的原因
    return noProduct ? scopeProblem(form) : '这个产品的 BOM 里还没有可选的部件，请先让技术把 BOM 配齐。';
  }
  // 能自己建的，带他去建，不用等别人
  if (canEditOperations.value) return '';
  if (isMetalWorkshop.value) return metalOperationOptions.value.length ? '' : '这道工艺还没有工序，请车间主任先建好。';
  return form.operationProductNameOptions.value.length ? '' : '这道工艺还没有工价方案，请车间主任先建好。';
}

function scopeSteps({ form, selectedCraftId }: WageForm): GuideStep[] {
  return [
    {
      key: 'task',
      phase: 0,
      text: '先选要定工价的生产任务单。',
      tip: '可以直接打单号找。',
      target: byTestId('wage-task-select'),
      done: Boolean(form.scheduleProductId)
    },
    {
      key: 'workshop',
      phase: 0,
      text: '选你的车间。',
      target: byTestId('wage-workshop-select'),
      done: Boolean(form.workshopId)
    },
    {
      key: 'craft',
      phase: 0,
      text: '选工艺。',
      target: byTestId('wage-craft-select'),
      done: Boolean(selectedCraftId.value)
    }
  ];
}

const pipeSections = () => document.querySelectorAll('[data-testid="metal-pipe"]');

/** 一道工序都还没有：先去建 */
function noOperationStep({ metalOperationPickerVisible }: WageForm): GuideStep {
  const base = { phase: 1, done: false };
  if (metalOperationPickerVisible.value) {
    return {
      ...base,
      key: 'close-metal',
      text: '还没有管材工序，先关掉这个窗口去建。',
      target: find('.metal-operation-dialog [aria-label="关闭"]')
    };
  }
  return {
    ...base,
    key: 'create-operations',
    text: '还没有管材工序，点「编辑工序」先建几道。',
    tip: '可以一次加多道，存完接着选。',
    target: byTestId('add-operation-button')
  };
}

function metalSteps(wage: WageForm, { pipe: current }: WageGuideState, { showPipe }: WageGuideActions): GuideStep[] {
  const { form, metalOperationPickerVisible, selectedMetalOperationKeys, bomItemsForCraft: pipes } = wage;
  const selected = [...selectedMetalOperationKeys.value];
  if (!wage.metalOperationOptions.value.length) return [noOperationStep(wage)];
  if (!metalOperationPickerVisible.value) {
    return [
      {
        key: 'open-metal',
        phase: 1,
        text: '点「工价选择」，挑要做的工序。',
        target: byTestId('choose-metal-operations'),
        done: form.lines.length > 0
      }
    ];
  }
  const total = pipes.value.length;
  return [
    ...pipes.value.map((pipe, index): GuideStep => {
      const count = selected.filter(key => key.startsWith(`${pipe.id}:`)).length;
      return {
        key: `pipe:${index}`,
        phase: 1,
        text: `第 ${index + 1} 根，共 ${total} 根：「${pipe.name}」要做哪几道工序，就点哪几个。`,
        tip: count
          ? `可以点好几个，已选 ${count} 道。`
          : '可以点好几个，点错了再点一下就取消。这根不做就点「下一根」。',
        target: () => pipeSections()[index],
        done: index < current,
        action: { label: index + 1 < total ? '下一根' : '都选好了', run: () => showPipe(index + 1) }
      };
    }),
    {
      key: 'generate-metal',
      phase: 1,
      text: selected.length ? `一共选了 ${selected.length} 道，点「生成明细」。` : '还没选工序，回去点一下要做的工序。',
      target: byTestId('generate-wage-lines'),
      done: false,
      action: { label: '再看一遍', run: () => showPipe(0) }
    }
  ];
}

/** 选方案窗口里名字对得上的那张卡片 */
const schemeCard = (name: string) => () =>
  [...document.querySelectorAll<HTMLElement>('.wage-operation-dialog [data-scheme]')].find(
    card => card.dataset.scheme === name
  );

/** 车缝、裁剪先说清楚这次做哪几个部位 */
function partsStep(wage: WageForm, release: () => void): GuideStep[] {
  const { picksParts, isSewingCraft, form, operationManagerVisible } = wage;
  if (!picksParts.value) return [];
  const count = form.partIds.length;
  return [
    {
      key: 'parts',
      phase: 0,
      text: '这次做哪几个部位？做哪个就选哪个。',
      tip: count
        ? `可以选好几个，已选 ${count} 个。`
        : `可以选好几个。${isSewingCraft.value ? '外发出去的不在里面。' : ''}`,
      target: byTestId('wage-part-select'),
      done: count > 0,
      // 已经去选方案了，就不停在这里
      hold: operationManagerVisible.value || form.operationProductName ? undefined : 'choosing',
      action: count ? { label: '选好了', run: release } : undefined
    }
  ];
}

function pickSchemeStep({ scheduleProduct, operationProductNameOptions }: WageForm): GuideStep {
  const product = scheduleProduct.value?.product_name ?? '';
  const suggested = suggestScheme(product, operationProductNameOptions.value);
  const base = { key: 'pick-scheme', phase: 1, done: false };
  if (!operationProductNameOptions.value.length) {
    return {
      ...base,
      key: 'create-scheme',
      text: '还没有方案，点「新建方案」先建一个。',
      tip: '建好以后直接用上，工序会自动列出来。',
      target: find('.wage-operation-dialog [data-testid="scheme-new"]')
    };
  }
  if (suggested) {
    return {
      ...base,
      text: `这张单做的是「${product}」，看看「${suggested}」这个方案对不对。`,
      tip: '对就点方案上的「选用」，工序会自动列出来。不对就找别的。',
      target: schemeCard(suggested)
    };
  }
  return {
    ...base,
    text: `这张单做的是「${product}」，找做法一样的方案，点它上面的「选用」。`,
    tip: '看方案里列的工序，和你车间实际做的一样就对了。没有合适的，点「新建方案」，或者复制一个来改。',
    target: find('.wage-operation-dialog .scheme-grid')
  };
}

function schemeSteps(wage: WageForm): GuideStep[] {
  const { form, operationManagerVisible } = wage;
  const chosen = Boolean(form.operationProductName);
  if (operationManagerVisible.value && !chosen) return [pickSchemeStep(wage)];
  if (operationManagerVisible.value) {
    return [
      {
        key: 'close-scheme',
        phase: 1,
        text: '看完了点右上角关闭，接着填工价。',
        target: find('.wage-operation-dialog [aria-label="关闭"]'),
        done: false
      }
    ];
  }
  return [
    {
      key: 'open-scheme',
      phase: 1,
      text: '点这里选工价方案，没有合适的就新建。',
      target: byTestId('choose-operation-scheme'),
      done: chosen
    }
  ];
}

const partIds = ['metal-bom-display-select', 'bom-display-select'];
const units: Partial<Record<FormLine['counting_mode'], string>> = { SET: '套', PIECE: '根' };
const perTime = (line: FormLine) => units[line.counting_mode] ?? '件';
const isPriced = ({ price }: FormLine) => isUnitPrice(price);

interface LineView {
  line: FormLine;
  index: number;
  name: string;
  /** 不做的工序，提交时会略过 */
  skipped: boolean;
  /** 可以不做的工序才有这句 */
  hint: string;
  skip?: GuideStep['action'];
}

function partStep(wage: WageForm, view: LineView): GuideStep {
  const { line, index, name, skipped, hint, skip } = view;
  const target = cell(index, partIds);
  const base = { key: `part:${index}`, phase: 2, target };
  if (line.bom_line_id && wage.requiredQuantity(line) === null) {
    return {
      ...base,
      text: '这个部位的用量在 BOM 里还没配齐，换一个，或者去掉这一行。',
      done: skipped,
      action: { label: '去掉这一行', run: () => wage.removeLine(index) }
    };
  }
  const done = skipped || Boolean(line.bom_line_id);
  return { ...base, text: `「${name}」做的是哪个部位？选一下。`, tip: hint, done, action: skip };
}

function priceStep(wage: WageForm, { line, index, name, skipped, hint, skip }: LineView): GuideStep {
  const wrong = line.price.trim() !== '' && !isPriced(line);
  const part = wage.usesBomName.value && line.display_name ? `${line.display_name}。` : '';
  return {
    key: `price:${index}`,
    phase: 2,
    text: wrong ? '单价只能填数字，比如 0.5。' : `「${name}」做一次给多少钱？`,
    tip: `${part}填数字就行，比如 0.5，填完按回车。一件要做几次的，再改后面一格的次数。${hint}`,
    target: cell(index, ['wage-unit-price']),
    done: skipped || isPriced(line),
    hold: 'typing',
    autoFocus: true,
    action: skip
  };
}

function lineSteps(wage: WageForm, state: WageGuideState, actions: WageGuideActions): GuideStep[] {
  const { form, usesBomName, operationName, lineStarted } = wage;
  const anyPriced = form.lines.some(line => line.status === 'ACTIVE' && lineStarted(line) && isPriced(line));

  function stepsOf(line: FormLine, index: number): GuideStep[] {
    // 方案带出来但还没动过的工序可以不做
    const optional = !lineStarted(line);
    const view: LineView = {
      line,
      index,
      name: operationName(line.operation_id) || '这道工序',
      skipped: optional && state.restSkipped,
      hint: optional && form.lines.length > 1 ? '这道不做就空着，直接点你要做的那一行。' : '',
      skip: optional && anyPriced ? { label: '其余的不做，去提交', run: actions.skipRest } : undefined
    };
    return [
      ...(usesBomName.value ? [partStep(wage, view)] : []),
      {
        key: `operation:${index}`,
        phase: 2,
        text: '这一行做哪道工序？选一下。',
        target: cell(index, ['wage-operation-select']),
        done: view.skipped || Boolean(line.operation_id)
      },
      priceStep(wage, view)
    ];
  }

  const rows = form.lines.map((line, index) => ({ line, index }));
  return fromRow(rows, state.line)
    .filter(({ line }) => line.status === 'ACTIVE')
    .flatMap(({ line, index }) => stepsOf(line, index));
}

function submitStep(wage: WageForm): GuideStep {
  const lines = wage.form.lines.filter(wage.lineStarted);
  const count = (line: FormLine) => (Number(line.times) > 1 ? `（${line.price} × ${line.times} 次）` : '');
  const problem = scopeProblem(wage) || linesProblem(wage, lines) || partsProblem(wage.unpricedParts.value);
  const base = { key: 'submit', phase: 3, target: byTestId('submit-wage'), done: false };
  if (problem) return { ...base, text: '还差一点才能提交。', tip: problem };
  return {
    ...base,
    text: '核对一下，对了就点「提交」。',
    list: lines
      .filter(line => line.status === 'ACTIVE')
      .map(line => {
        const part = wage.usesBomName.value && line.display_name ? `${line.display_name} · ` : '';
        return `${part}${wage.operationName(line.operation_id)}：${line.declared_price} 元 / ${perTime(line)}${count(line)}`;
      }),
    tip: '不对就直接在表格里改。提交后交给厂长审批。'
  };
}

/** 被退回的，或者给已批准的改价：在表格里改好，再核对提交 */
function correctionSteps(wage: WageForm, { corrected }: WageGuideState, actions: WageGuideActions): GuideStep[] {
  return [
    {
      key: 'correct',
      phase: 0,
      text: wage.changingApproved.value
        ? '要改哪道工序，直接在表格里改它的单价或次数。'
        : `退回原因：${wage.returnReason.value}`,
      tip: wage.changingApproved.value
        ? '「以往工价」是现在用的价，可以对着改。不做的工序，把状态改成「作废」。改好了点「改好了」。'
        : '直接在表格里改单价、次数，或者加行、删行。改好了点「改好了」。',
      target: find(wageTable),
      done: corrected,
      action: { label: '改好了', run: actions.corrected }
    },
    { ...submitStep(wage), phase: 1 }
  ];
}

/** 新建工价的每一步，全部由表单当前的内容推出 */
export function wageSteps(wage: WageForm, state: WageGuideState, actions: WageGuideActions): GuideStep[] {
  if (wage.returnReason.value || wage.changingApproved.value) return correctionSteps(wage, state, actions);
  const scope = scopeSteps(wage);
  if (scope.some(step => !step.done)) return scope;
  const reason = deadEnd(wage);
  if (reason) {
    const action = { label: '换一张单', run: actions.changeTask };
    return [{ key: 'blocked', phase: 0, text: '这张单现在定不了工价。', tip: reason, done: false, action }];
  }
  return [
    ...partsStep(wage, actions.release),
    ...(wage.isMetalWorkshop.value ? metalSteps(wage, state, actions) : schemeSteps(wage)),
    ...lineSteps(wage, state, actions),
    submitStep(wage)
  ];
}
