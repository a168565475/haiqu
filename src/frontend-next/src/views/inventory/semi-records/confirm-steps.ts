import type { GuideStep } from '@/hooks/use-step-guide';
import { formatQuantity } from '@/utils/format';
import type { GuideContext } from '@/components/guide/guide-context';
import { find, selectBox } from '@/components/guide/guide-targets';
import { blockedStep } from '@/components/guide/quantity-steps';
import type { SemiReceiptRecord } from '@/types/internalReceipt';
import { detailLines } from '@/views/workshop/semi-receipts/receipt-display';
import type { useRecordDetail } from './use-record-detail';

export type RecordDetail = ReturnType<typeof useRecordDetail>;

export const confirmPhases = ['选入库单', '点数', '选库区', '确认入库'];

const area = '[data-testid="placement"]';

const lineText = (row: SemiReceiptRecord) =>
  detailLines(row).map(line => {
    const color = 'product_color' in line && typeof line.product_color === 'string' ? line.product_color : '';
    const name = [color, line.attributes.part_name].filter(Boolean).join(' ');
    return `${name}：${formatQuantity(line.quantity, line.unit)}`;
  });

/** 库区常常是自动带出来的，要说清楚放在哪 */
function placeText({ detail, placement }: RecordDetail) {
  const { placements, sharedSewingPlacement, zoneId } = placement;
  const items = detail.value?.batch_items ?? [];
  const ids =
    items.length && !sharedSewingPlacement.value ? items.map(item => placements.value[item.id]?.zone) : [zoneId.value];
  const zone = new Set(ids).size === 1 && detail.value?.zones?.find(({ id }) => id === ids[0]);
  return zone ? `现在选的是 ${zone.warehouse} / ${zone.name}，放别处就先改上面的。` : '';
}

/** 逐色改过库区后还空着的那一款 */
function missingPlace({ detail, placement }: RecordDetail): GuideStep[] {
  if (placement.sharedSewingPlacement.value) return [];
  return (detail.value?.batch_items ?? []).flatMap(item => {
    const place = placement.placements.value[item.id];
    if (!place || (place.warehouse && place.zone)) return [];
    const field = place.warehouse ? '库区' : '半成品仓';
    return [
      {
        key: `place:${item.id}`,
        phase: 2,
        text: `「${item.product_color || item.product}」放在哪个${field === '库区' ? '库区' : '仓'}？`,
        target: selectBox(`${item.product_color}${field}`),
        done: false
      }
    ];
  });
}

/** 仓库确认半成品入库的每一步，全部由来源详情窗口当前的内容推出 */
export function confirmSteps(record: RecordDetail, guide: GuideContext): GuideStep[] {
  const { detail, detailError, placement } = record;
  if (!detail.value) {
    return detailError.value ? [blockedStep('这张单没有读出来。', detailError.value, guide.changeDoc)] : [];
  }
  if (!placement.warehousePlacement.value) {
    return [blockedStep('这张单不用再入库。', '它已经入过库，或者不是车间交来的。', guide.changeDoc)];
  }
  if (!placement.warehouseOptions.value.length) {
    return [blockedStep('没有能放的半成品仓。', '先请管理员把半成品仓和库区建好。', guide.changeDoc)];
  }
  const several = Boolean(detail.value.batch_items?.length);
  return [
    {
      key: 'count',
      phase: 1,
      text: '把货点一遍，跟单子对一对。',
      list: lineText(detail.value),
      tip: '数目不对就先别入库，点「关闭」，让车间重新交。',
      target: find('[data-testid="receipt-lines"]'),
      done: guide.settled.has('count'),
      action: { label: '数目都对', run: () => guide.settle('count') }
    },
    {
      key: 'warehouse',
      phase: 2,
      text: '放进哪个仓？',
      tip: several ? '这里选一次，几款一起跟着变。' : undefined,
      target: selectBox('半成品仓', area),
      done: Boolean(placement.warehouseId.value) || placement.hasSelectedZone.value
    },
    {
      key: 'zone',
      phase: 2,
      text: '放在哪个库区？',
      tip: several && !placement.sharedSewingPlacement.value ? '有哪一款放别处的，下面可以单独改。' : undefined,
      target: selectBox('库区', area),
      done: placement.hasSelectedZone.value || Boolean(placement.zoneId.value)
    },
    ...missingPlace(record),
    {
      key: 'confirm',
      phase: 3,
      text: '货放好了，就点「确认入库」。',
      tip: detailError.value || `${placeText(record)}点了以后就算进库存。`,
      target: find('[data-testid="confirm-receipt-in-detail"]'),
      done: false
    }
  ];
}
