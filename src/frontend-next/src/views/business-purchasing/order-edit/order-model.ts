import { createClientUuid } from '@/utils/clientUuid';
import type {
  AttachmentUse,
  BizFile,
  BizOptions,
  Clause,
  OrderBatch,
  OrderContent,
  OrderLine,
  OrderProduct,
  OrderRole
} from '@/types/businessPurchasing';
import { cleanNumber } from './paste-lines';

export const ROLES: { key: OrderRole; label: string }[] = [
  { key: 'salesperson', label: '业务' },
  { key: 'purchaser', label: '采购' },
  { key: 'order_follower', label: '跟单' },
  { key: 'inspector', label: '验货员' }
];
const SPECS = ['布料', '管材', '塑料件', '单个净重', '承重', '尺寸', '包装要求', '辅料'];

export type DraftLine = Omit<OrderLine, 'amount' | 'quantity' | 'cartons' | 'unit_price'> & {
  quantity: string;
  cartons: string;
  unit_price: string;
};
export type DraftProduct = Omit<OrderProduct, 'lines'> & { key: string; lines: DraftLine[] };
export type DraftBatch = Omit<OrderBatch, 'quantities'> & { key: string; quantities: Record<string, string> };
export type Draft = Omit<OrderContent, 'products' | 'batches' | 'template_outdated' | 'deposit_amount' | 'people'> & {
  people?: OrderContent['people'];
  products: DraftProduct[];
  batches: DraftBatch[];
  deposit_amount: string;
};

export const newLine = (isSample = false): DraftLine => ({
  id: null,
  key: createClientUuid(),
  color: '',
  color_image: null,
  quantity: '',
  cartons: '',
  unit_price: '',
  is_sample: isSample
});
export const newProduct = (): DraftProduct => ({
  id: null,
  key: createClientUuid(),
  name: '',
  specs: SPECS.map(label => ({ label, value: '' })),
  note: '',
  internal_note: '',
  images: [],
  lines: [newLine()]
});
export const newBatch = (): DraftBatch => ({
  id: null,
  key: createClientUuid(),
  delivery_on: null,
  note: '',
  quantities: {}
});

const copyClauses = (clauses: Clause[]) => clauses.map(row => ({ ...row }));
/** 条款里要填包装方式的，先带出默认的那种；这一单已经挑好的留着 */
export function fillPacking(clauses: Clause[], phrases: BizOptions['phrases'], chosen = ''): Clause[] {
  const standard = phrases.find(row => row.kind === 'PACKING' && row.is_default)?.text ?? '';
  return clauses.map(({ fill: _fill, ...row }) =>
    row.body.includes('{包装}') ? { ...row, fill: chosen || standard } : row
  );
}

export function newDraft(options: BizOptions, today: string): Draft {
  const buyers = options.buyers.filter(row => !row.is_disabled);
  return {
    order_no: '',
    buyer: buyers.length === 1 ? buyers[0].id : null,
    supplier: null,
    salesperson: options.employees.some(row => row.id === options.me && row.jobs.includes('salesperson'))
      ? options.me
      : null,
    purchaser: null,
    inspector: null,
    order_follower: null,
    signed_on: today,
    delivery_kind: 'DATE',
    delivery_on: null,
    delivery_days: null,
    delivery_ready_on: null,
    delivery_text: '',
    payment_term: '',
    payment_text: '',
    taxed: true,
    deposit_overridden: false,
    deposit_amount: '',
    internal_note: '',
    template_version: options.template?.id ?? null,
    clauses: fillPacking(options.template?.content.clauses ?? [], options.phrases),
    products: [newProduct()],
    batches: [],
    attachments: []
  };
}

const plain = (value: string | null) => (value === null ? '' : value.replace(/(\.\d*?)0+$/, '$1').replace(/\.$/, ''));

export function fromContent(content: OrderContent): Draft {
  return {
    ...content,
    deposit_amount: plain(content.deposit_amount),
    clauses: copyClauses(content.clauses),
    attachments: content.attachments.map(row => ({ ...row })),
    products: content.products.map(product => ({
      ...product,
      key: createClientUuid(),
      specs: withCommonSpecs(product.specs.map(row => ({ ...row }))),
      images: [...product.images],
      lines: product.lines.map(({ amount: _amount, ...line }) => ({
        ...line,
        quantity: line.quantity === null ? '' : String(line.quantity),
        cartons: plain(line.cartons),
        unit_price: plain(line.unit_price)
      }))
    })),
    batches: content.batches.map(batch => ({
      ...batch,
      key: createClientUuid(),
      quantities: Object.fromEntries(Object.entries(batch.quantities).map(([key, value]) => [key, String(value)]))
    }))
  };
}

/** 填了内容但不是数字 */
export const isWrong = (value: string, whole = false) => value.trim() !== '' && cleanNumber(value, whole) === null;
/** 千分位、货币符号去掉再提交 */
const number = (value: string, whole = false) => (value.trim() === '' ? null : cleanNumber(value, whole));

/** 四舍五入到分；先消掉浮点误差再进位 */
export const cents = (value: number) => Math.round(Number((value * 100).toPrecision(15))) / 100;
const toNumber = (value: string, whole = false) => Number(number(value, whole) ?? 0);
export const lineAmount = (line: DraftLine) =>
  line.is_sample ? 0 : cents(toNumber(line.quantity, true) * toNumber(line.unit_price));

export function orderTotals(draft: Pick<Draft, 'products'>) {
  const lines = draft.products.flatMap(product => product.lines);
  const goods = lines.filter(line => !line.is_sample);
  return {
    quantity: goods.reduce((sum, line) => sum + toNumber(line.quantity, true), 0),
    cartons: cents(goods.reduce((sum, line) => sum + toNumber(line.cartons), 0)),
    amount: cents(goods.reduce((sum, line) => sum + lineAmount(line), 0))
  };
}

/** 不是数字的有几格；有就先不保存，免得悄悄变成空的 */
export function wrongCount(draft: Draft): number {
  const lines = draft.products.flatMap(product => product.lines);
  const kept = new Set(lines.map(line => line.key));
  const batches =
    draft.delivery_kind === 'BATCHES' ? draft.batches.flatMap(batch => Object.entries(batch.quantities)) : [];
  return [
    ...lines.flatMap(line => [
      isWrong(line.quantity, true),
      isWrong(line.cartons),
      !line.is_sample && isWrong(line.unit_price)
    ]),
    ...batches.map(([key, value]) => kept.has(key) && isWrong(value, true)),
    isWrong(draft.deposit_amount)
  ].filter(Boolean).length;
}

/** 合同编号、供货单位、品名一样都没填：存了在列表里就是一条空的，不让存 */
export const isBlank = (draft: Draft) =>
  !draft.order_no.trim() && !draft.supplier && !draft.products.some(product => product.name.trim());

/** 回车多出来的空白行不算数：不提醒、也不保存；整个产品都空着时留一行 */
export function usedLines(product: DraftProduct): DraftLine[] {
  const used = product.lines.filter(
    line =>
      line.is_sample ||
      line.color_image ||
      [line.color, line.quantity, line.cartons, line.unit_price].some(value => value.trim())
  );
  return used.length ? used : product.lines.slice(0, 1);
}

export function toPayload(draft: Draft) {
  const { attachments, products, batches, people: _people, ...rest } = draft;
  const kept = new Set(products.flatMap(product => usedLines(product).map(line => line.key)));
  return {
    ...rest,
    deposit_amount: draft.deposit_overridden || draft.payment_term === 'OTHER' ? number(draft.deposit_amount) : null,
    clauses: draft.clauses.length ? draft.clauses : null,
    products: products.map(({ key: _key, images, lines: _lines, ...product }, index) => ({
      ...product,
      specs: product.specs.filter(row => row.value.trim()),
      image_ids: images.map(file => file.id),
      lines: usedLines(products[index]).map(({ color_image, ...line }) => ({
        ...line,
        quantity: number(line.quantity, true),
        cartons: number(line.cartons),
        unit_price: line.is_sample ? '0' : number(line.unit_price),
        color_image_id: color_image?.id ?? null
      }))
    })),
    batches: batches.map(({ key: _key, ...batch }) => ({
      ...batch,
      // 删掉的颜色行，批次里的数量跟着不要了
      quantities: Object.fromEntries(
        Object.entries(batch.quantities)
          .map(([key, value]) => [key, Number(number(value, true) ?? 0)] as const)
          .filter(([key, value]) => kept.has(key) && value > 0)
      )
    })),
    attachments: attachments.map(row => ({ file_id: row.id, use: row.use }))
  };
}

/** 常用规格一直列着，没填的不印 */
function withCommonSpecs(specs: DraftProduct['specs']): DraftProduct['specs'] {
  const used = new Set(specs.map(row => row.label));
  return [...specs, ...SPECS.filter(label => !used.has(label)).map(label => ({ label, value: '' }))];
}

export const asAttachment = (file: BizFile): BizFile & { use: AttachmentUse } => ({
  ...file,
  use: file.content_type.startsWith('image/') ? 'APPENDIX' : 'ARCHIVE'
});

const chineseDate = (value: string) => {
  const [year, month, day] = value.split('-').map(Number);
  return `${year}年${month}月${day}日`;
};

/** 合同第二条会写成什么样；和后端 order_text.py 的写法一致，只给人看，合同以后端生成的为准 */
export function deliverySentence(
  draft: Pick<Draft, 'delivery_kind' | 'delivery_on' | 'delivery_days' | 'delivery_text' | 'batches'>,
  hasDeposit: boolean
): string {
  if (draft.delivery_kind === 'AFTER_READY') {
    if (!draft.delivery_days) return '';
    return `合同确认后，${hasDeposit ? '付清定金、' : ''}确认好唛头和样品起${draft.delivery_days}天内完货。`;
  }
  if (draft.delivery_kind === 'BATCHES') {
    if (!draft.batches.length || draft.batches.some(batch => !batch.delivery_on)) return '';
    return `分批完货：${draft.batches.map((batch, index) => `第${index + 1}批${chineseDate(batch.delivery_on!)}前`).join('，')}。`;
  }
  if (draft.delivery_kind === 'TEXT') {
    const text = draft.delivery_text.trim();
    return !text || /[。！!]$/.test(text) ? text : `${text}。`;
  }
  return draft.delivery_on ? `${chineseDate(draft.delivery_on)}前完货。` : '';
}
