import type { Ref } from 'vue';
import type { GuideStep } from '@/hooks/use-step-guide';
import type { GuideContext } from '@/components/guide/guide-context';
import { find } from '@/components/guide/guide-targets';
import type { ConsumableOptionsResponse } from '@/types/consumables';

/** 耗材收发窗口的状态 */
export interface ConsumableEntry {
  form: Record<
    | 'name'
    | 'specification'
    | 'unit'
    | 'quantity'
    | 'supplier_name'
    | 'unit_price'
    | 'consumable_id'
    | 'recipient_name',
    string
  >;
  inbound: Ref<boolean>;
  options: Ref<ConsumableOptionsResponse>;
  loadingOptions: Ref<boolean>;
  saving: Ref<boolean>;
  saveError: Ref<string>;
  saved: Ref<boolean>;
}

export const consumablePhases = ['选耗材', '填数量', '核对保存'];

const input = (field: string) => find(`[data-field="${field}"] .el-input`);
const isNumber = (value: string) => /^\d+(\.\d+)?$/.test(value.trim()) && Number(value) > 0;

/** 可以选以前的，也可以直接打字；打字时不抢走，点“填好了”再往下 */
function writeOrPick(entry: ConsumableEntry, guide: GuideContext) {
  return (field: 'name' | 'specification' | 'unit' | 'supplier_name', phase: number, text: string): GuideStep => {
    const filled = Boolean(entry.form[field].trim());
    return {
      key: field,
      phase,
      text,
      tip: '以前填过的，在下面点一下就行；没有就直接打字。',
      target: input(field),
      done: filled,
      hold: 'choosing',
      autoFocus: true,
      action: filled ? { label: '填好了', run: guide.release } : undefined
    };
  };
}

function quantityStep({ form, options }: ConsumableEntry, verb: string, limit: string): GuideStep {
  const unit = options.value.data.find(item => item.id === form.consumable_id)?.unit || form.unit;
  const valid = isNumber(form.quantity);
  return {
    key: 'quantity',
    phase: 1,
    text: `这次${verb}多少${unit}？`,
    tip: `${form.quantity && !valid ? '只能填大于 0 的数。' : limit}填完按回车。`,
    target: input('quantity'),
    done: valid,
    hold: 'typing',
    autoFocus: true
  };
}

function inboundSteps(entry: ConsumableEntry, guide: GuideContext): GuideStep[] {
  const { form } = entry;
  const ask = writeOrPick(entry, guide);
  const priceValid = !form.unit_price.trim() || isNumber(form.unit_price);
  return [
    ask('name', 0, '是什么耗材？比如胶带、手套。'),
    ask('specification', 0, '什么规格？'),
    ask('unit', 0, '按什么单位算？比如卷、双。'),
    quantityStep(entry, '入库', ''),
    ask('supplier_name', 1, '哪家供应商的？'),
    {
      key: 'unit_price',
      phase: 1,
      text: priceValid ? '多少钱一个？知道就填。' : '单价只能填数字，比如 2.5。',
      tip: '不知道就不用填。填完按回车。',
      target: input('unit_price'),
      done: priceValid && (Boolean(form.unit_price.trim()) || guide.settled.has('unit_price')),
      hold: 'typing',
      autoFocus: true,
      action: form.unit_price.trim() ? undefined : { label: '不填', run: () => guide.settle('unit_price') }
    }
  ];
}

function outboundSteps(entry: ConsumableEntry): GuideStep[] {
  const { form, options } = entry;
  return [
    {
      key: 'consumable_id',
      phase: 0,
      text: '发出去的是什么耗材？',
      tip: options.value.data.length ? '可以直接打名字找。' : '还没有耗材，要先入库才能发。',
      target: find('[data-field="consumable_id"] .el-select'),
      done: Boolean(form.consumable_id)
    },
    quantityStep(entry, '发出去', '不能比现有的多。'),
    {
      key: 'recipient_name',
      phase: 1,
      text: '谁领走的？写他的名字。',
      tip: '填完按回车。',
      target: input('recipient_name'),
      done: Boolean(form.recipient_name.trim()),
      hold: 'typing',
      autoFocus: true
    }
  ];
}

/** 耗材入库、出库的每一步，全部由窗口当前的内容推出 */
export function consumableSteps(entry: ConsumableEntry, guide: GuideContext): GuideStep[] {
  const { form, inbound, options, saveError } = entry;
  const chosen = options.value.data.find(item => item.id === form.consumable_id);
  const summary = inbound.value
    ? [`${form.name} ${form.specification}：${form.quantity} ${form.unit}`, `供应商：${form.supplier_name}`]
    : [
        `${chosen?.name ?? ''} ${chosen?.specification ?? ''}：${form.quantity} ${chosen?.unit ?? ''}`,
        `领用人：${form.recipient_name}`
      ];
  return [
    ...(inbound.value ? inboundSteps(entry, guide) : outboundSteps(entry)),
    {
      key: 'save',
      phase: 2,
      text: '核对一下，对了就点「保存」。',
      list: summary,
      tip: saveError.value || undefined,
      target: find('[data-testid="save-consumable"]'),
      done: false
    }
  ];
}
