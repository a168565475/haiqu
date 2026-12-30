import { usedLines } from './order-model';
import type { Draft } from './order-model';

/** key 对应格子上的 data-blank，点一下就跳过去 */
export interface Missing {
  key: string;
  label: string;
}

/** 合同上还空着的地方，边填边算；真正能不能生成以后端检查为准 */
export function missingBlanks(draft: Draft, choosesSupplier = true): Missing[] {
  const found: Missing[] = [];
  const need = (missing: boolean, key: string, label: string) => {
    if (missing) found.push({ key, label });
  };
  need(!draft.order_no.trim(), 'order_no', '合同编号');
  need(!draft.salesperson, 'salesperson', '业务');
  need(!draft.signed_on, 'signed_on', '日期');
  need(!draft.buyer, 'buyer', '购货单位');
  // 供应商由采购来选；业务员只要定好交给哪个采购
  if (choosesSupplier) need(!draft.supplier, 'supplier', '供货单位');
  else need(!draft.purchaser, 'purchaser', '采购');
  if (!draft.products.length) need(true, 'products', '产品');
  draft.products.forEach(product => {
    need(!product.name.trim(), `name:${product.key}`, '品名');
    usedLines(product).forEach(line => {
      need(!line.quantity.trim(), `quantity:${line.key}`, '数量');
      need(!line.is_sample && !line.unit_price.trim(), `unit_price:${line.key}`, '单价');
    });
  });
  if (draft.delivery_kind === 'BATCHES') {
    need(!draft.batches.length, 'delivery', '交期');
    draft.batches.forEach((batch, index) => need(!batch.delivery_on, `batch:${batch.key}`, `第${index + 1}批交期`));
    draft.products.forEach(product =>
      usedLines(product)
        .filter(line => !line.is_sample && line.quantity.trim())
        .forEach(line => {
          const planned = draft.batches.reduce((sum, batch) => sum + (Number(batch.quantities[line.key]) || 0), 0);
          need(planned !== Number(line.quantity), `split:${line.key}`, `${line.color || product.name || ''}分批数量`);
        })
    );
  } else if (draft.delivery_kind === 'AFTER_READY') need(!draft.delivery_days, 'delivery', '交期');
  else if (draft.delivery_kind === 'TEXT') {
    need(!draft.delivery_text.trim(), 'delivery', '交期');
    need(Boolean(draft.delivery_text.trim()) && !draft.delivery_on, 'delivery_rough', '大概哪天');
  } else need(!draft.delivery_on, 'delivery', '交期');
  need(
    draft.clauses.some(row => row.body.includes('{包装}') && !row.fill?.trim()),
    'packing',
    '包装方式'
  );
  need(!draft.payment_term, 'payment', '付款方式');
  need(draft.payment_term === 'OTHER' && !draft.payment_text.trim(), 'payment_text', '付款怎么写');
  return found;
}

/** 同样的名字合成一个，比如三个颜色都没填数量 */
export function groupMissing(rows: Missing[]): (Missing & { count: number })[] {
  const groups = new Map<string, Missing & { count: number }>();
  rows.forEach(row => {
    const group = groups.get(row.label);
    if (group) group.count += 1;
    else groups.set(row.label, { ...row, count: 1 });
  });
  return [...groups.values()];
}
