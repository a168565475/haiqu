import { fetchSemiReceiptRecords } from '@/api/internalReceipts';
import { joinNote, singleDoc } from '@/components/guide/doc-guide';
import type { DocGuide } from '@/components/guide/doc-guide';
import type { SemiReceiptRecord } from '@/types/internalReceipt';
import { rowQuantity } from '@/views/workshop/semi-receipts/receipt-display';

/** 接口一次最多给这么多条，入过库的也在里面 */
const PAGE_SIZE = 100;

/** 仓库确认车间交来的半成品 */
export const semiConfirmGuide: DocGuide<SemiReceiptRecord> = {
  key: 'semi-confirm',
  title: '教我确认入库',
  question: '车间交来的是哪张单？点一下就开始。',
  placeholder: '打任务单号或产品名字',
  empty: '现在没有等着入库的半成品。',
  note: '这里列的是车间交上来、还没入库的单子。',
  async load(search) {
    const { items } = await fetchSemiReceiptRecords({
      direction: 'IN',
      source: 'INTERNAL',
      search,
      page: 1,
      page_size: PAGE_SIZE
    });
    return items
      .filter(row => row.status === 'PENDING')
      .map(row =>
        singleDoc(
          {
            key: row.id,
            title: row.production_order || row.receipt_number,
            note: joinNote([
              row.source_display,
              row.product,
              rowQuantity(row),
              row.submitted_by && `${row.submitted_by}交`
            ])
          },
          row
        )
      );
  }
};
