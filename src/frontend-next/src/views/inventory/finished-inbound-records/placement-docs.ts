import { fetchFinishedRecords } from '@/api/finishedReceipts';
import { DOC_LIMIT, joinNote, singleDoc } from '@/components/guide/doc-guide';
import type { DocGuide } from '@/components/guide/doc-guide';
import type { FinishedRecord } from '@/types/finishedReceipts';
import { quantity } from '@/views/workshop/finished-receipts/finished-display';

/** 仓库确认车间交来的成品 */
export const placementGuide: DocGuide<FinishedRecord> = {
  key: 'finished-confirm',
  title: '教我确认入库',
  question: '车间交来的是哪张单？点一下就开始。',
  placeholder: '打任务单号或品名',
  empty: '现在没有等着入库的成品。',
  note: '这里列的是装配车间交上来、还没入库的单子。',
  async load(q) {
    const { items } = await fetchFinishedRecords({
      q,
      source: 'ASSEMBLY',
      exclude_sample: true,
      status: 'PENDING',
      group_pending: true,
      page: 1,
      page_size: DOC_LIMIT
    });
    return items.map(row =>
      singleDoc(
        {
          key: row.id,
          title: row.task_number_snapshot || row.receipt_number,
          note: joinNote([
            row.product_name_snapshot,
            row.batch_items?.length ? `${row.batch_items.length} 种颜色` : row.actual_color,
            quantity(row)
          ])
        },
        row
      )
    );
  }
};
