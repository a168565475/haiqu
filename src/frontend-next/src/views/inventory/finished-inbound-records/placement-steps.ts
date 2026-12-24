import type { GuideStep } from '@/hooks/use-step-guide';
import type { GuideContext } from '@/components/guide/guide-context';
import { find, inputBox, selectBox } from '@/components/guide/guide-targets';
import { blockedStep } from '@/components/guide/quantity-steps';
import type { FinishedPlacement, FinishedRecord } from '@/types/finishedReceipts';
import { quantity } from '@/views/workshop/finished-receipts/finished-display';
import { validBoxQuantity } from '../FinishedPlacementFields.vue';
import type { PlacementState } from './use-placement';

export const placementPhases = ['选入库单', '点数', '选库位', '确认入库'];

const area = '[data-testid="placement-form"]';
const colorOf = (row: FinishedRecord) => row.actual_color || row.product_name_snapshot;
const countText = (target: FinishedRecord) =>
  (target.batch_items?.length ? target.batch_items : [target]).map(row => `${colorOf(row)}：${quantity(row)}`);

const fields: Array<{ key: keyof FinishedPlacement; label: string; text: string; tip?: string }> = [
  { key: 'warehouseId', label: '成品仓', text: '放进哪个仓？' },
  { key: 'zoneId', label: '库区', text: '放在哪个库区？' },
  { key: 'locationId', label: '库位', text: '放在哪个库位？', tip: '可以直接打库位号找。' }
];

/** 几种颜色时上面统一选一次；逐色改过后还空着的单独补 */
function placeSteps({ placement, batchRows, placementReady }: PlacementState): GuideStep[] {
  const several = batchRows.value.length > 0;
  const shared = fields.map<GuideStep>(({ key, label, text, tip }) => ({
    key,
    phase: 2,
    text,
    tip: several ? '这里选一次，几种颜色一起跟着变。' : tip,
    target: selectBox(label, area),
    done: placementReady.value || Boolean(placement[key])
  }));
  const single = batchRows.value.flatMap(({ item, place }, index) => {
    const missing = fields.find(field => !place[field.key]);
    if (!missing) return [];
    const row = `${area} [data-testid="finished-batches"] .el-table__body tbody > tr:nth-child(${index + 1})`;
    return [
      {
        key: `place:${item.id}`,
        phase: 2,
        text: `「${colorOf(item)}」${missing.text}`,
        target: selectBox(missing.label, row),
        done: false
      }
    ];
  });
  return [...shared, ...single];
}

/** 仓库确认成品入库的每一步，全部由确认窗口当前的内容推出 */
export function placementSteps(state: PlacementState, guide: GuideContext): GuideStep[] {
  const { placementTarget, placementOptions, placementError, placement, batchRows } = state;
  const target = placementTarget.value;
  if (!target) return [];
  if (!placementOptions.value) return [blockedStep('库位没有读出来。', placementError.value, guide.changeDoc)];
  const boxes = batchRows.value.length ? batchRows.value.map(({ place }) => place.perBox) : [placement.perBox];
  const boxesValid = boxes.every(validBoxQuantity);
  return [
    {
      key: 'count',
      phase: 1,
      text: '把货点一遍，跟单子对一对。',
      list: countText(target),
      tip: '数目不对就先别入库，点「取消」，让车间重新交。',
      target: find('[data-testid="placement-facts"]'),
      done: guide.settled.has('count'),
      action: { label: '数目都对', run: () => guide.settle('count') }
    },
    ...placeSteps(state),
    {
      key: 'per-box',
      phase: 2,
      text: boxesValid ? '一箱装多少？装了箱的填一下。' : '每箱数量只能填整数，比如 4。',
      tip: '没装箱就不用填。填完按回车。',
      target: inputBox('每箱数量', area),
      done: boxesValid && (boxes.some(Boolean) || guide.settled.has('per-box')),
      hold: 'typing',
      autoFocus: true,
      action: boxesValid ? { label: '没装箱，不填', run: () => guide.settle('per-box') } : undefined
    },
    {
      key: 'confirm',
      phase: 3,
      text: '货放好了，就点「确认入库」。',
      tip: placementError.value || '点了以后就算进成品库存，可以出货了。',
      target: find('[data-testid="submit-placement"]'),
      done: false
    }
  ];
}
