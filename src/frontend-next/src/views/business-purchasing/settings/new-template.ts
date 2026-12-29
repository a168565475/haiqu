import type { TaxedPair, TemplateContent } from '@/types/businessPurchasing';

const pair = (): TaxedPair => ({ taxed: '', untaxed: '' });
const TERMS = ['FULL_MONTHLY', 'FULL_ON_DELIVERY', 'D20_ON_DELIVERY', 'D20_MONTHLY', 'D30_ON_DELIVERY', 'D30_MONTHLY'];

/** 第一次用时的空白条款；原文由客户定，不写在代码里 */
export const newTemplate = (): TemplateContent => ({
  clauses: [
    { key: 'goods', title: '供货说明', body: '' },
    { key: 'delivery', title: '交货期限', body: '[[红大:{交期}]]' },
    { key: 'packing', title: '包装及箱唛', body: '[[红大:{包装}]]' },
    { key: 'production', title: '大货生产要求', body: '' },
    { key: 'payment', title: '付款方式', body: '{付款方式}' },
    { key: 'quality', title: '品质要求', body: '' },
    { key: 'secrecy', title: '商业保密要求', body: '' },
    { key: 'special', title: '特别说明', body: '' },
    { key: 'dispute', title: '解决合同纠纷方式', body: '' }
  ],
  payment_sentences: Object.fromEntries(TERMS.map(term => [term, pair()])),
  overridden_sentences: { ON_DELIVERY: pair(), MONTHLY: pair() },
  footer: ''
});
