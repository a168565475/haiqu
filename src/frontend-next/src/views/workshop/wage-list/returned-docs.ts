import { fetchWageSchemes } from '@/api/workshopReporting';
import { DOC_LIMIT, joinNote, singleDoc } from '@/components/guide/doc-guide';
import type { DocGuide } from '@/components/guide/doc-guide';

/** “教我改退回的工价”：先选是哪一份 */
export const returnedGuide: DocGuide<string> = {
  key: 'wage-returned',
  title: '教我改退回的工价',
  question: '改哪一份？点一下就开始。',
  placeholder: '方案号、任务单号或产品',
  empty: '没有被退回的工价。',
  async load(keyword) {
    const { data } = await fetchWageSchemes({
      page: 1,
      page_size: DOC_LIMIT,
      status: 'RETURNED',
      search: keyword || undefined
    });
    return data.map(row =>
      singleDoc(
        {
          key: row.id,
          title: `${row.production_task.task_number} · ${row.product.name}`,
          note: joinNote([row.workshop.name, row.scheme_number])
        },
        row.id
      )
    );
  }
};
