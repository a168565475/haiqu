import type { GuideStep } from '@/hooks/use-step-guide';
import type { GuideContext } from '@/components/guide/guide-context';
import { find, firstInput, labelled } from '@/components/guide/guide-targets';
import { blockedStep, countText } from '@/components/guide/quantity-steps';
import { tableRows } from '@/components/guide/table-rows';
import type { DispositionKind, OutsourcingQualityDetail, OutsourcingQualityLine } from '@/types/outsourcingQuality';

type CheckRow = OutsourcingQualityLine & { defective: string; reason: string; zone: string | null };

/** 外发回货检验窗口公开的状态 */
export interface OutsourcingCheck {
  detail?: OutsourcingQualityDetail;
  rows: CheckRow[];
  loading: boolean;
  saving: boolean;
  error: string;
  needsRefresh: boolean;
  editable?: boolean;
  finished: boolean;
  /** 合格数；不良数填得不对时为空 */
  accepted: (row: CheckRow) => string;
  /** 不良数和收货时登记的不一样，货要挪到别的库区 */
  destination: (row: CheckRow) => DispositionKind | null;
}

export const checkPhases = ['选回货单', '检验', '核对提交'];
const area = '[data-testid="outsourcing-quality-lines"]';
const CHECKED = 'checked';

const nameOf = (row: CheckRow) => row.part_name || row.product_name;
const field = (index: number, label: string, box: string) => () =>
  tableRows(area)
    [index]?.querySelector(`input${labelled(label)}`)
    ?.closest(box);

function rowSteps({ rows, detail, accepted, destination }: OutsourcingCheck): GuideStep[] {
  return rows.flatMap<GuideStep>((row, index) => {
    const name = nameOf(row);
    const valid = accepted(row) !== '';
    const bad = valid && Number(row.defective) > 0;
    const kind = destination(row);
    const zones = kind ? (detail?.disposition_zones[kind] ?? []) : [];
    return [
      {
        key: `defective:${row.id}`,
        phase: 1,
        text: `「${name}」有多少是坏的？`,
        tip: `一共收了 ${countText(row.received_quantity)} ${row.unit}，填 0 到这个数之间的整数。填完按回车。`,
        target: field(index, '不良数量', '.el-input'),
        done: valid,
        hold: 'typing',
        autoFocus: true
      },
      {
        key: `reason:${row.id}`,
        phase: 1,
        text: `「${name}」坏在哪？写一下。`,
        tip: '比如“喷漆掉色”。写完按回车。',
        target: field(index, '不良原因', '.el-input'),
        done: !bad || Boolean(row.reason.trim()),
        hold: 'typing',
        autoFocus: true
      },
      {
        key: `zone:${row.id}`,
        phase: 1,
        text: `「${name}」${kind === 'DEFECTIVE' ? '坏的' : '好的'}挪到哪个库区？`,
        tip: zones.length ? '货也要跟着搬过去。' : '没有能选的库区，先请管理员建一个。',
        target: field(index, '移入库区', '.el-select'),
        done: !kind || zones.some(zone => zone.id === row.zone)
      }
    ];
  });
}

/** 检验加工厂来货的每一步，全部由检验窗口当前的内容推出 */
export function outsourcingCheckSteps(check: OutsourcingCheck, guide: GuideContext): GuideStep[] {
  const { rows, detail, error, needsRefresh, editable } = check;
  if (!detail || needsRefresh) return [blockedStep('这一批现在不能检验。', error || '请重新读取。', guide.changeDoc)];
  if (!editable) return [blockedStep('这一批不用再检验。', '它已经检验过了，或者你没有检验的权限。', guide.changeDoc)];
  const bad = rows.filter(row => Number(row.defective) > 0);
  return [
    {
      key: CHECKED,
      phase: 1,
      text: '一样一样看质量。有坏的，在那一行填「不良数」。',
      tip: bad.length ? `现在有 ${bad.length} 样有坏的。` : '好的不用填。',
      target: find(area),
      reveal: firstInput('不良数量', area),
      done: guide.settled.has(CHECKED),
      action: { label: bad.length ? '都看完了' : '全部合格', run: () => guide.settle(CHECKED) }
    },
    ...rowSteps(check),
    {
      key: 'submit',
      phase: 2,
      text: '核对一下，对了就点「确认质检」。',
      list: bad.length
        ? bad.map(row => `${nameOf(row)}：坏 ${countText(row.defective)} ${row.unit}`)
        : [`${rows.length} 样全部合格`],
      tip: error || undefined,
      target: find('[data-testid="confirm-quality"]'),
      done: false
    }
  ];
}
