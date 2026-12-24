import type { GuideStep } from '@/hooks/use-step-guide';
import type { GuideContext } from '@/components/guide/guide-context';
import { find, firstInput } from '@/components/guide/guide-targets';
import { blockedStep } from '@/components/guide/quantity-steps';
import { hasReturn, materialTitle, quantityHint, receivedInput, validRow } from './quality-line';
import type { QualityRow } from './quality-line';
import type { useQualityForm } from './use-quality-form';

export type QualityForm = ReturnType<typeof useQualityForm>;

export const qualityPhases = ['选入库单', '检验', '核对提交'];
const area = '[data-testid="quality-lines"]';
const CHECKED = 'checked';

const field = (row: QualityRow, name: string) => () =>
  document.querySelector(`${area} [data-line-id="${row.line.id}"] ${name} input`)?.closest('.el-input');

/** 填了退货的行：数量要对，原因最好写上 */
function returnSteps(rows: QualityRow[], guide: GuideContext): GuideStep[] {
  return rows.flatMap<GuideStep>(row => {
    const name = materialTitle(row.line);
    const reasonKey = `reason:${row.line.id}`;
    if (!validRow(row)) {
      return {
        key: `return:${row.line.id}`,
        phase: 1,
        text: `「${name}」要退多少${row.quantityInputUnit}？`,
        tip: `${quantityHint(row)}一共到了 ${receivedInput(row)} ${row.quantityInputUnit}，不退就填 0。`,
        target: field(row, '.return-quantity-cell'),
        done: false,
        hold: 'typing',
        autoFocus: true
      };
    }
    if (!hasReturn(row)) return [];
    return {
      key: reasonKey,
      phase: 1,
      text: `「${name}」为什么退？写一下。`,
      tip: '比如“10 根弯了”。采购要拿这个去找供应商。写完按回车。',
      target: field(row, '.quality-remark-cell'),
      done: Boolean(row.qualityRemark.trim()) || guide.settled.has(reasonKey),
      hold: 'typing',
      autoFocus: true,
      action: row.qualityRemark.trim() ? undefined : { label: '不写了', run: () => guide.settle(reasonKey) }
    };
  });
}

/** 品质检验的每一步，全部由表单当前的内容推出 */
export function qualitySteps(form: QualityForm, guide: GuideContext): GuideStep[] {
  const { rows, loadError, asking } = form;
  if (loadError.value) return [blockedStep('这一批现在不能检验。', loadError.value, guide.changeDoc)];
  if (!rows.value.length) return [blockedStep('没有要检验的货。', '这一批可能已经检验过了。', guide.changeDoc)];
  if (asking.value) {
    return [
      {
        key: 'ask',
        phase: 2,
        text: '再点一次「确认质检」就办好了。',
        tip: '还想改就点「取消」。',
        target: () => document.querySelector('.el-message-box__btns .el-button--primary'),
        done: false
      }
    ];
  }
  const returned = rows.value.filter(hasReturn);
  return [
    {
      key: CHECKED,
      phase: 1,
      text: '一样一样看质量。有坏的，在那一行填「退货数量」。',
      tip: returned.length ? `现在有 ${returned.length} 样要退。` : '好的不用填。',
      target: find(area),
      reveal: firstInput('退货数量', area),
      done: guide.settled.has(CHECKED),
      action: { label: returned.length ? '都看完了' : '全部合格', run: () => guide.settle(CHECKED) }
    },
    ...returnSteps(rows.value, guide),
    {
      key: 'submit',
      phase: 2,
      text: '核对一下，对了就点「确认质检」。',
      list: returned.length
        ? returned.map(row => `${materialTitle(row.line)}：退 ${row.returnQuantity} ${row.quantityInputUnit}`)
        : [`${rows.value.length} 样全部合格，不退货`],
      tip: returned.length ? '点了以后会开退货单，库存和应付跟着减。' : undefined,
      target: find('.submit-bar .el-button--primary'),
      done: false
    }
  ];
}
