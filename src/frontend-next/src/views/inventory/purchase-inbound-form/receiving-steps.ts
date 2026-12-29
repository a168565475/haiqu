import type { GuideStep } from '@/hooks/use-step-guide';
import { materialSpecificationValue } from '@/utils/materialAttributes';
import type { GuideContext } from '@/components/guide/guide-context';
import { find, firstInput, inputBox, selectBox } from '@/components/guide/guide-targets';
import { blockedStep } from '@/components/guide/quantity-steps';
import { missingOverReceiptRemark, validQuantity } from './receiving-line';
import type { ReceivingRow } from './receiving-line';
import { materialTitle } from './receiving-text';
import type { InboundForm } from './use-inbound-form';
import { isUnordered } from './use-receiving-pick';

export const receivingPhases = ['选单子', '点数', '选库区', '核对提交'];
export const receivingArea = '.line-tables';

const PICKED = 'picked';
const COUNTED = 'counted';

/** 引导里说的一行：名字、第几项，和找它的办法 */
interface RowView {
  row: ReceivingRow;
  number: number;
  name: string;
}

const rowField =
  ({ row }: RowView, selector: string, box: string) =>
  () =>
    document.querySelector(`${receivingArea} tr[data-row-id="${row.line.id}"] ${selector}`)?.closest(box);
const quantityField = (view: RowView) => rowField(view, '.quantity-input input', '.el-input');

function rowViews({ materialTables, selectedRows }: InboundForm): RowView[] {
  const chosen = new Set(selectedRows.value.map(row => row.line.id));
  return materialTables.value
    .flatMap(table => table.rows)
    .filter(({ row }) => chosen.has(row.line.id))
    .map(({ row, number }) => {
      const detail = materialSpecificationValue(row.line);
      return { row, number, name: [materialTitle(row.line), detail === '—' ? '' : detail].filter(Boolean).join(' ') };
    });
}

/** 按任务收货先选材料，或按供应商选；选了才列物料 */
function pickSteps({ pick, rows }: InboundForm): GuideStep[] {
  const { panelOpen } = pick;
  return [
    {
      key: 'pick',
      phase: 1,
      text: panelOpen.value ? '这次到的是什么材料？点一下选上，再点「确定」。' : '先点「选择材料」。',
      tip: '可以多选。想按送货的那家来找，点「按供应商」。',
      target: panelOpen.value ? find('.source-picker') : find('[data-testid="pick-material"]'),
      done: !panelOpen.value && rows.value.length > 0,
      hold: 'choosing'
    }
  ];
}

/** 到了哪几样、各多少：数量已经带出来的只改对不上的；没下采购单的到货要逐样填 */
function countSteps(form: InboundForm, views: RowView[], guide: GuideContext): GuideStep[] {
  const { mode, rows } = form;
  const table = find(receivingArea);
  if (mode.value === 'SAMPLE') {
    return [
      {
        key: COUNTED,
        phase: 1,
        text: '打样的材料要全部到齐才能入库。点一点，都到了吗？',
        tip: '没到齐就先别收，等到齐了一起收。',
        target: table,
        done: guide.settled.has(COUNTED),
        action: { label: '都到齐了', run: () => guide.settle(COUNTED) }
      }
    ];
  }
  if (mode.value === 'DIRECT') {
    const ordered = views.some(({ row }) => !isUnordered(row.line));
    return [
      {
        key: COUNTED,
        phase: 1,
        text: ordered
          ? '下过单的，数量已经带出来了。一样一样点数，对不上的改成实际收到的数。'
          : '这次到了哪几样？到了的，把数量填上。',
        tip: `没到的那样，把数量清掉就不入库。没下单的，到了才填。现在填了 ${views.length} 样。`,
        target: views[0] && ordered ? quantityField(views[0]) : table,
        reveal: firstInput('到货数量', receivingArea),
        done: guide.settled.has(COUNTED) && views.length > 0,
        action: views.length ? { label: '数目都对了', run: () => guide.settle(COUNTED) } : undefined
      }
    ];
  }
  return [
    {
      key: PICKED,
      phase: 1,
      text: '这次到了哪几样？没到的，把前面的勾去掉。',
      tip: `现在勾了 ${views.length} 样，一共 ${rows.value.length} 样。`,
      target: table,
      done: views.length > 0 && guide.settled.has(PICKED),
      action: views.length ? { label: '勾好了', run: () => guide.settle(PICKED) } : undefined
    },
    {
      key: COUNTED,
      phase: 1,
      text: '一样一样点数，看「本次到货数量」对不对。',
      tip: '对不上的，改成实际收到的数。',
      target: views[0] ? quantityField(views[0]) : table,
      done: guide.settled.has(COUNTED),
      action: { label: '数目都对了', run: () => guide.settle(COUNTED) }
    }
  ];
}

/** 每一行还差什么，一样一样补 */
function rowSteps(form: InboundForm, view: RowView): GuideStep[] {
  const { mode, validSupplier } = form;
  const { row, name, number } = view;
  const over = missingOverReceiptRemark(row, mode.value);
  const supplier: GuideStep = {
    key: `supplier:${number}`,
    phase: 1,
    text: `「${name}」是哪家供应商送的？`,
    tip: '以前供过这样料的排在前面。打名字或拼音首字母也能找。',
    target: selectBox(`第 ${number} 项供应商`),
    done: validSupplier(row)
  };
  const quantity: GuideStep = {
    key: `quantity:${number}`,
    phase: 1,
    text: `「${name}」实际到了多少？`,
    tip: `按${row.quantityInputUnit || '单位'}填，要大于 0。填完按回车。`,
    target: quantityField(view),
    done: validQuantity(row, mode.value),
    hold: 'typing',
    autoFocus: true
  };
  const remark: GuideStep = {
    key: `remark:${number}`,
    phase: 1,
    text: `「${name}」比采购的多，写一下为什么多收。`,
    tip: '比如“供应商多送，采购同意收”。没多收就把数量改回来。',
    target: rowField(view, '.remark-cell input', '.el-input'),
    done: !over,
    hold: 'typing',
    autoFocus: true
  };
  return [supplier, quantity, remark];
}

/** 还没选库区的，几样一起选；一起选不了的逐行选 */
function zoneSteps(form: InboundForm, views: RowView[]): GuideStep[] {
  const { validRowZone, bulk, bulkWarehouses, bulkReadyToApply, bulkApplyLabel, applyBulkZone, validRowWarehouse } =
    form;
  const missing = views.filter(({ row }) => !validRowZone(row));
  if (!missing.length) return [];
  if (form.isDirect) {
    const place = (label: string, text: string): GuideStep => ({
      key: label,
      phase: 2,
      text,
      target: selectBox(label),
      done: false
    });
    if (form.rows.value.filter(row => !validRowZone(row)).length > 1) {
      return [place('没选位置的放在', `有 ${missing.length} 样还没说放哪，在这里一次选好。`)];
    }
    return missing.map(({ name, number }) => place(`第 ${number} 项存放位置`, `「${name}」放在哪？`));
  }
  if (missing.length > 1 && bulkWarehouses.value.length && !bulk.category) {
    return [
      {
        key: 'bulk-warehouse',
        phase: 2,
        text: `有 ${missing.length} 样还没说放哪。先选一个仓，几样一起填。`,
        tip: '有放别处的，填完再单独改那一行。',
        target: selectBox('批量材料仓'),
        done: Boolean(bulk.warehouseId)
      },
      {
        key: 'bulk-zone',
        phase: 2,
        text: '放在哪个库区？',
        target: selectBox('批量库区'),
        done: Boolean(bulk.zoneId)
      },
      {
        key: 'bulk-apply',
        phase: 2,
        text: `点「${bulkApplyLabel.value}」，几样一起填上。`,
        target: () => document.querySelector('[data-testid="apply-bulk-zone"]'),
        done: false,
        action: bulkReadyToApply.value ? { label: '帮我填上', run: applyBulkZone } : undefined
      }
    ];
  }
  return missing.map(({ row, name, number }) => {
    const warehouse = validRowWarehouse(row);
    return {
      key: `zone:${number}`,
      phase: 2,
      text: `「${name}」放在哪个${warehouse ? '库区' : '仓'}？`,
      target: selectBox(`第 ${number} 项${warehouse ? '库区' : '材料仓'}`),
      done: false
    };
  });
}

/** 库区常常是自动带出来的，核对时要说清楚放在哪 */
function placeText({ options }: InboundForm, views: RowView[]) {
  const names = new Set(
    views.map(({ row }) => {
      const warehouse = options.value.warehouses.find(item => item.id === row.warehouseId);
      const zone = options.value.zones.find(item => item.id === row.zoneId);
      return [warehouse?.warehouse_name, zone?.zone_name].filter(Boolean).join(' / ');
    })
  );
  return `放在 ${[...names].join('、')}，放别处就先改那一行的库区。`;
}

/** 采购收货的每一步，全部由表单当前的内容推出 */
export function receivingSteps(form: InboundForm, submitText: string, guide: GuideContext): GuideStep[] {
  const { loadError, rows, isSample, isDirect, form: inbound } = form;
  if (loadError.value) return [blockedStep('这张单现在不能收货。', loadError.value, guide.changeDoc)];
  const picks = isDirect ? pickSteps(form) : [];
  // 还没选材料，表上是空的，先选
  if (picks.some(step => !step.done)) return picks;
  if (!rows.value.length) return [blockedStep('这张单没有要收的货。', '采购的都收完了。', guide.changeDoc)];
  const views = rowViews(form);
  return [
    ...picks,
    ...countSteps(form, views, guide),
    ...views.flatMap(view => rowSteps(form, view)),
    ...zoneSteps(form, views),
    {
      key: 'date',
      phase: 3,
      text: '选到货日期，不能选今天以后的。',
      target: inputBox('到货日期'),
      done: Boolean(inbound.inboundDate)
    },
    {
      key: 'submit',
      phase: 3,
      text: `核对一下，对了就点「${submitText}」。`,
      list: views.map(({ row, name }) => `${name}：${row.receivedQuantity} ${row.quantityInputUnit}`),
      tip: `${placeText(form, views)}到货日期 ${inbound.inboundDate}。${isSample.value ? '点了以后直接入库。' : '点了以后算进库存，再等品质检验。'}`,
      target: find('.submit-bar .el-button--primary'),
      done: false
    }
  ];
}
