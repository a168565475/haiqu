import type { GuideStep } from '@/hooks/use-step-guide';
import type { GuideContext } from '@/components/guide/guide-context';
import { find, inputBox, selectBox } from '@/components/guide/guide-targets';
import { blockedStep } from '@/components/guide/quantity-steps';
import { fromRow, tableRows } from '@/components/guide/table-rows';
import type { MaterialFieldDefinition } from '@/types/materialCatalog';
import { configurationError, identityFields, mustChoose, transferRowError } from './transfer-errors';
import { CATEGORY_LABELS, displayedFields, fieldLabel, mergeFields, validValue, valuesFor } from './transfer-row';
import type { TransferRow } from './transfer-row';
import type { TransferForm } from './use-transfer-form';

export const transferPhases = ['收还是发', '选材料', '填数量', '核对保存'];
export const transferArea = '.transfer-table';

/** 明细表里第几格：序号、品名在前，属性在中间，单位、仓库、库区在后 */
const LEADING_CELLS = 2;
const cellSelect = (row: number, cell: number) => () =>
  tableRows(transferArea)[row]?.cells[cell]?.querySelector('.el-select');

interface RowView {
  row: TransferRow;
  index: number;
  fields: MaterialFieldDefinition[];
  /** 整张表的属性列；各行共用 */
  columns: MaterialFieldDefinition[];
}

const nameOf = ({ row, index }: RowView) => row.catalog?.name || `第 ${index + 1} 行`;

function attributeSteps(view: RowView, guide: GuideContext): GuideStep[] {
  const { row, index, fields, columns } = view;
  const chosen = (key: string) => validValue(row.attributes[key] || '');
  const choices = fields
    .filter(field => field.key !== 'section_size' || Boolean(row.attributes.shape))
    .filter(field => valuesFor(row, field.key).length);
  // 规格、尺寸这些至少要选一项；前面都没选，最后一项就不能再跳过
  const identities = identityFields(row).some(chosen)
    ? []
    : choices.filter(field => identityFields(row).includes(field.key));
  const lastIdentity = identities.at(-1);
  return choices.map(field => {
    const key = `${row.key}:${field.key}`;
    const required = mustChoose(row, field.key) || field === lastIdentity;
    const label = fieldLabel(field);
    const cell = LEADING_CELLS + columns.findIndex(column => column.key === field.key);
    return {
      key,
      phase: 1,
      text: `「${nameOf(view)}」的${label}是哪一种？`,
      tip: `${field === lastIdentity && identities.length > 1 ? `${identities.map(fieldLabel).join('、')}至少选一项。` : ''}可以直接打字找。`,
      target: cellSelect(index, cell),
      done: chosen(field.key) || (!required && guide.settled.has(key)),
      action: required ? undefined : { label: '不清楚，先不填', run: () => guide.settle(key) }
    };
  });
}

function placeSteps(form: TransferForm, view: RowView): GuideStep[] {
  const { row, index, columns } = view;
  const { unitsFor, zonesFor, direction } = form;
  const place = LEADING_CELLS + columns.length;
  const verb = direction.value === 'IN' ? '放进' : '从';
  return [
    {
      key: `${row.key}:unit`,
      phase: 1,
      text: `「${nameOf(view)}」按什么单位算？`,
      target: cellSelect(index, place),
      done: Boolean(row.unitId) || !unitsFor(row).length
    },
    {
      key: `${row.key}:warehouse`,
      phase: 1,
      text: `「${nameOf(view)}」${verb}哪个仓${direction.value === 'IN' ? '' : '拿'}？`,
      target: cellSelect(index, place + 1),
      done: Boolean(row.warehouseId)
    },
    {
      key: `${row.key}:zone`,
      phase: 1,
      text: `「${nameOf(view)}」${verb}哪个库区${direction.value === 'IN' ? '' : '拿'}？`,
      tip: zonesFor(row).length ? undefined : '这个仓还没有库区，先请管理员添加。',
      target: cellSelect(index, place + 2),
      done: Boolean(row.zoneId)
    }
  ];
}

function countSteps(form: TransferForm, view: RowView): GuideStep[] {
  const { row, index } = view;
  const tube = row.category === 'tube';
  const unit = tube ? '根' : form.unitsFor(row).find(item => item.id === row.unitId)?.unit_name || '';
  const whole = ['根', '支', '套'].includes(unit);
  const quantity = Number(row.quantity);
  const valid = quantity > 0 && (!whole || Number.isInteger(quantity));
  const input: Pick<GuideStep, 'phase' | 'hold' | 'autoFocus'> = { phase: 2, hold: 'typing', autoFocus: true };
  const length: GuideStep = {
    ...input,
    key: `${row.key}:length`,
    text: `「${nameOf(view)}」一根有多长？填几米。`,
    tip: '比如 6 米就填 6。填完按回车。',
    target: inputBox(`第 ${index + 1} 行单根长度（米）`),
    done: Number(row.rawLength) > 0
  };
  return [
    {
      ...input,
      key: `${row.key}:quantity`,
      text: `「${nameOf(view)}」${form.direction.value === 'IN' ? '收进来' : '发出去'}多少${unit}？`,
      tip: `${row.quantity && !valid ? `只能填${whole ? '整数' : '大于 0 的数'}。` : ''}填完按回车。`,
      target: inputBox(`第 ${index + 1} 行数量`),
      done: valid
    },
    ...(tube ? [length] : [])
  ];
}

function rowSteps(form: TransferForm, view: RowView, guide: GuideContext): GuideStep[] {
  const { row, index } = view;
  const problem = configurationError(row, form.categories.value);
  const material: GuideStep = {
    key: `${row.key}:material`,
    phase: 1,
    text: index ? `第 ${index + 1} 样是什么材料？` : '是什么材料？选品名。',
    tip: '可以直接打字找。',
    target: selectBox(`第 ${index + 1} 行品名`),
    done: Boolean(row.catalogId)
  };
  if (!row.catalogId || row.selectionLoading) return [material];
  if (problem || row.selectionError) {
    return [
      {
        ...material,
        key: `${row.key}:configuration`,
        text: `「${nameOf(view)}」现在还不能用，换一个品名，或者请管理员处理。`,
        tip: problem || row.selectionError,
        done: false
      }
    ];
  }
  return [material, ...attributeSteps(view, guide), ...placeSteps(form, view), ...countSteps(form, view)];
}

/** 核对时说清多少、放哪；库区常常是自动带出来的 */
function rowText({ options, unitsFor }: TransferForm, row: TransferRow) {
  const unit = row.category === 'tube' ? '根' : unitsFor(row).find(item => item.id === row.unitId)?.unit_name;
  const warehouse = options.value.warehouses.find(item => item.id === row.warehouseId)?.warehouse_name;
  const zone = options.value.zones.find(item => item.id === row.zoneId)?.zone_name;
  return `${row.catalog?.name}：${row.quantity} ${unit ?? ''}（${[warehouse, zone].filter(Boolean).join(' / ')}）`;
}

/** 材料收发的每一步，全部由表单当前的内容推出 */
export function transferSteps(form: TransferForm, guide: GuideContext): GuideStep[] {
  const { canEdit, blocked, direction, sectionFilter, rows, categories, options, form: head, validationHint } = form;
  if (!canEdit.value) return [blockedStep('你没有材料收发的权限。', '找管理员开通。')];
  if (blocked.value)
    return [blockedStep('上次保存没有收到结果，页面锁住了。', '先请管理员查一下存进去没有，别再填一遍。')];
  const verb = direction.value === 'IN' ? '入库' : '出库';
  // 换了类别是一批新材料，要重新问一次
  const more = `more:${sectionFilter.value}`;
  const fields = rows.value.map(row => displayedFields(row, categories.value));
  const columns = mergeFields(fields);
  const sources = { categories: categories.value, options: options.value };
  // 用户点了哪一行，就先说哪一行
  const views = fromRow(
    rows.value.map((row, index) => ({ row, index, fields: fields[index]!, columns })),
    guide.line
  );
  return [
    {
      key: 'direction',
      phase: 0,
      text: '材料是收进来，还是发出去？',
      tip: `现在选的是「${verb}」。采购来的货、车间领的料不在这里办，这里只登记别的，比如盘点多了少了。`,
      target: selectBox('收发方向'),
      done: guide.settled.has('direction'),
      action: { label: `就是${verb}`, run: () => guide.settle('direction') }
    },
    {
      key: 'section',
      phase: 0,
      text: '是哪一类材料？',
      tip: `现在选的是「${CATEGORY_LABELS[sectionFilter.value]}」。`,
      target: find('[data-testid="transfer-section-filter"]'),
      done: guide.settled.has('section') || rows.value.some(row => row.catalogId),
      action: { label: '就是这一类', run: () => guide.settle('section') }
    },
    ...views.flatMap(view => rowSteps(form, view, guide)),
    {
      key: 'more',
      phase: 2,
      text: '还有别的材料吗？有就点「添加一行」。',
      tip: '一张单只能放同一类的材料。',
      target: find('[data-testid="add-transfer-row"]'),
      done: guide.settled.has(more),
      action: { label: '没有了', run: () => guide.settle(more) }
    },
    {
      key: 'remark',
      phase: 3,
      text: `为什么${verb}？在备注里写一句。`,
      tip: '比如“盘点多出 20 根”。写完按回车。',
      target: inputBox('备注'),
      done: Boolean(head.remark.trim()),
      hold: 'typing',
      autoFocus: true
    },
    {
      key: 'submit',
      phase: 3,
      text: `核对一下，对了就点「保存${verb}」。`,
      list: rows.value.filter(row => !transferRowError(row, sources)).map(row => rowText(form, row)),
      tip: validationHint.value || form.submitError.value || `日期 ${head.transferDate}。点了以后库存马上变。`,
      target: find('[data-testid="save-transfer"]'),
      done: false
    }
  ];
}
