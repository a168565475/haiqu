import { fetchWageSchemes } from '@/api/workshopReporting';
import { DOC_LIMIT, joinNote, singleDoc } from '@/components/guide/doc-guide';
import type { DocGuide } from '@/components/guide/doc-guide';
import type { WageScheme } from '@/types/workshopReporting';

const toDoc = (row: WageScheme) =>
  singleDoc(
    {
      key: row.id,
      title: `${row.production_task.task_number} · ${row.product.name}`,
      note: joinNote([row.workshop.name, row.scheme_number])
    },
    row.id
  );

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
    return data.map(toDoc);
  }
};

/** “教我改已批准的工价”：已经有一份变更在办的不能再开一份 */
export const changeGuide: DocGuide<string> = {
  key: 'wage-change',
  title: '教我改已批准的工价',
  question: '改哪一份？点一下就开始。',
  placeholder: '方案号、任务单号或产品',
  empty: '没有能改价的工价。',
  note: '改完要重新审批，批准以后才按新工价算。以前报过的工不变。',
  async load(keyword) {
    const { data } = await fetchWageSchemes({
      page: 1,
      page_size: DOC_LIMIT,
      status: 'APPROVED',
      search: keyword || undefined
    });
    return data.filter(row => row.can_create_change).map(toDoc);
  }
};
