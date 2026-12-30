import { h } from 'vue';
import { ElMessage, ElMessageBox } from 'element-plus';
import { deleteBizOrder, deleteBizSample, fetchBizOrder, fetchBizSample } from '@/api/businessPurchasing';
import type { OrderDetail, Sample } from '@/types/businessPurchasing';
import { bizError, isStale } from './biz-access';
import { yuan } from './payment-status';

/** 真删：先说清楚连着删掉哪些，点了就没了 */
export async function confirmDelete(title: string, lines: string[] = []): Promise<boolean> {
  return ElMessageBox.confirm(h('div', [...lines.map(line => h('p', line)), h('p', '删掉后找不回来。')]), title, {
    confirmButtonText: '删除',
    cancelButtonText: '取消',
    type: 'warning',
    confirmButtonClass: 'el-button--danger'
  }).then(
    () => true,
    () => false
  );
}

const paidLine = (amount: number) => (amount ? `已经付过 ${yuan(amount)}，付款记录也会删掉` : '');

export function orderDeleteLines(order: OrderDetail): string[] {
  const { contracts, payments, shipments, invoices, adjustments } = order;
  const counts = [
    [contracts.length, '版合同'],
    [payments.length, '笔付款申请'],
    [shipments.length, '次出货'],
    [invoices.length, '张发票'],
    [adjustments.length, '笔扣款加款']
  ] as const;
  const together = counts.filter(([count]) => count).map(([count, label]) => `${count} ${label}`);
  return [
    together.length ? `一起删掉：${together.join('、')}` : '',
    payments.some(row => row.in_dingtalk && row.status === 'PENDING') ? '钉钉里正在批的付款会一起撤销' : '',
    paidLine(payments.filter(row => row.status === 'PAID').reduce((sum, row) => sum + Number(row.amount), 0)),
    adjustments.some(row => row.fixed) ? '抵在这张订单上的样品费会回到“待退”' : ''
  ].filter(Boolean);
}

export const sampleDeleteLines = (sample: Sample): string[] =>
  [
    sample.fee_paid_on ? paidLine(Number(sample.fee)) : '',
    sample.offset_order ? `订单 ${sample.offset_order.order_no} 上抵的货款会加回去` : ''
  ].filter(Boolean);

/** 返回删没删成；删不了的说明原因 */
async function remove(action: () => Promise<boolean>): Promise<boolean> {
  try {
    if (!(await action())) return false;
    ElMessage.success('已删除。');
    return true;
  } catch (error) {
    ElMessage.error(isStale(error) ? '别人刚改过，请刷新看过再删。' : bizError(error, '删除失败，请重试。'));
    return false;
  }
}

export const removeOrder = (id: string) =>
  remove(async () => {
    const { data, etag } = await fetchBizOrder(id);
    if (!data.allowed_actions.includes('delete')) {
      ElMessage.warning('这张订单已经付过款，要财务或超级管理员来删。');
      return false;
    }
    if (!(await confirmDelete(`删除订单 ${data.order_no || '（没填订单号）'}？`, orderDeleteLines(data)))) return false;
    const left = await deleteBizOrder(id, etag);
    if (left) ElMessage.warning({ message: left.data.notice, duration: 10000, showClose: true });
    return true;
  });

export const removeSample = (id: string) =>
  remove(async () => {
    const sample = await fetchBizSample(id);
    if (!sample.allowed_actions.includes('delete')) {
      ElMessage.warning('这张样品单的样品费已经付过，要财务或超级管理员来删。');
      return false;
    }
    if (!(await confirmDelete(`删除样品单 ${sample.sample_no}？`, sampleDeleteLines(sample)))) return false;
    await deleteBizSample(sample);
    return true;
  });
