import type { LocationQueryRaw } from 'vue-router';
import { fetchFinishedGoodsInventory } from '@/api/inventory';
import { DOC_LIMIT, joinNote, singleDoc } from '@/components/guide/doc-guide';
import type { DocGuide } from '@/components/guide/doc-guide';
import { outboundQuery, stockQuantity } from './stock-display';

/** 成品出库：列出有库存的任务单 */
export const outboundGuide: DocGuide<LocationQueryRaw> = {
  key: 'finished-outbound',
  title: '教我出库',
  question: '哪张生产任务单的货要出？点一下就开始。',
  placeholder: '打任务单号、品名或颜色',
  empty: '现在没有能出库的成品。',
  note: '这里列的是仓库里有货的任务单。',
  async load(q) {
    const { results } = await fetchFinishedGoodsInventory({
      page_by: 'task',
      exclude_sample: true,
      page: 1,
      page_size: DOC_LIMIT,
      q: q || undefined
    });
    return results.map(row =>
      singleDoc(
        {
          key: row.inventory_key,
          title: row.task_number || row.product_name || '没有任务单号的库存',
          note: joinNote([row.product_name, row.specification, `有 ${stockQuantity(row)}`])
        },
        outboundQuery(row, {})
      )
    );
  }
};
