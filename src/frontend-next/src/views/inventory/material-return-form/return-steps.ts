import type { GuideStep } from '@/hooks/use-step-guide';
import { compactDecimal } from '@/utils/compactDecimal';
import type { GuideContext } from '@/components/guide/guide-context';
import { find, inputBox, selectBox } from '@/components/guide/guide-targets';
import { blockedStep, countedText, distinctNames, isCounted, quantitySteps } from '@/components/guide/quantity-steps';
import { canSelect, lineError, requiresWeight, selectedZone } from './return-line';
import type { ReturnDraftLine } from './return-line';
import type { useReturnForm } from './use-return-form';

export type ReturnForm = ReturnType<typeof useReturnForm>;

/** 选料窗口公开的状态 */
export interface ReturnPicker {
  visible: boolean;
  checked: Set<string>;
  completeSelection: () => void;
}

export const returnPhases = ['选任务单', '选材料', '填数量', '核对提交'];
export const returnArea = '[data-testid="return-lines"]';

/** 登记时先看数量，再看库区和重量；这里只挑出数量的问题 */
function quantityProblem(row: ReturnDraftLine) {
  if (!row.quantity.trim()) return '';
  const message = lineError(row);
  const others = message.includes('库区') || message.includes('实收重量') || message === row.limit_reason;
  return others ? '' : message.replace(/。$/, '');
}

function lineSteps(rows: ReturnDraftLine[]): GuideStep[] {
  return rows.flatMap<GuideStep>(row => {
    const name = row.material_name;
    const zone: GuideStep = {
      key: `zone:${row.source_id}`,
      phase: 2,
      text: `「${name}」放回哪个库区？`,
      target: selectBox(`${name}收货库区`, returnArea),
      done: row.source_kind !== 'REGISTER' || Boolean(selectedZone(row))
    };
    const weight: GuideStep = {
      key: `weight:${row.source_id}`,
      phase: 2,
      text: `「${name}」称一下，有多少公斤？`,
      tip: '填完按回车。',
      target: inputBox(`${name}实收重量`, returnArea),
      done: !requiresWeight(row) || Number(row.weight_quantity) > 0,
      hold: 'typing',
      autoFocus: true
    };
    return [zone, weight];
  });
}

/** 登记退料的每一步，全部由表单当前的内容推出 */
export function returnSteps(form: ReturnForm, picker: ReturnPicker | undefined, guide: GuideContext): GuideStep[] {
  const { taskId, sources, etag, error, lines, submitted } = form;
  const submitButton = find('[data-testid="return-form"] footer .el-button--primary');
  if (submitted.value) {
    return [
      {
        key: 'retry',
        phase: 3,
        text: '还没收到结果，点「重试登记」再核对一次。',
        tip: '不会重复入库。',
        target: submitButton,
        done: false
      }
    ];
  }
  const task: GuideStep = {
    key: 'task',
    phase: 0,
    text: '退的是哪张生产任务单的料？',
    tip: '打几位单号就能找。',
    target: selectBox('生产任务单号'),
    done: Boolean(taskId.value)
  };
  if (!taskId.value) return [task];
  if (!etag.value) return [blockedStep('能退的料没有读出来。', error.value || '请重新选任务单。')];
  if (!sources.value.some(canSelect)) {
    return [blockedStep('这张单没有能退的料。', '领过料、仓库发了，才能退。选错了就重新选上面的任务单。')];
  }
  const count = picker?.checked.size ?? 0;
  if (picker?.visible) {
    return [
      {
        key: 'pick',
        phase: 1,
        text: '退回来的是哪几样？点一下那一行就选上，可以选好几样。',
        tip: `已选 ${count} 样。没看到的，换上面的「材料分区」找。`,
        target: find('.source-table'),
        done: false,
        action: count ? { label: '都选好了', run: picker.completeSelection } : undefined
      }
    ];
  }
  const names = distinctNames(
    lines.value,
    row => row.material_name,
    row => [row.specification, row.color].filter(Boolean).join(' ')
  );
  const quantities = lines.value.map((row, index) => ({
    name: names[index]!,
    unit: row.unit,
    max: row.source_kind === 'REGISTER' ? undefined : Number(compactDecimal(row.available_quantity)),
    value: row.quantity,
    error: quantityProblem(row)
  }));
  return [
    {
      key: 'open-picker',
      phase: 1,
      text: '点「添加退料材料」，选退回来的是哪几样。',
      target: find('[data-testid="add-return-lines"]'),
      done: lines.value.length > 0
    },
    ...quantitySteps({
      verb: '退',
      phase: 2,
      area: returnArea,
      input: 'input[aria-label$="本次退料数量"]',
      rows: quantities,
      line: guide.line
    }),
    ...lineSteps(lines.value),
    {
      key: 'submit',
      phase: 3,
      text: '核对一下，对了就点「确认退料入库」。',
      list: quantities.filter(isCounted).map(row => countedText(row, '退')),
      tip: error.value || '点了以后就算回库存。',
      target: submitButton,
      done: false
    }
  ];
}
