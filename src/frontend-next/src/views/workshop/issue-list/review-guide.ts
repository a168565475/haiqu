import { fetchMaterialIssues } from '@/api/materialIssues';
import { DOC_LIMIT, joinNote, singleDoc } from '@/components/guide/doc-guide';
import type { DocGuide } from '@/components/guide/doc-guide';

/** 仓库发料：列出等着审核的领料单，交上来早的在前面 */
export const reviewGuide: DocGuide<string> = {
  key: 'review',
  title: '教我发料',
  question: '给哪张领料单发料？点一下就开始。',
  placeholder: '打任务单号或领料人',
  empty: '现在没有等着发料的领料单。',
  note: '这里列的是车间交上来、还没发料的领料单。',
  async load(search) {
    const { data } = await fetchMaterialIssues({
      status: 'PENDING_REVIEW',
      search,
      ordering: 'created_at',
      page: 1,
      page_size: DOC_LIMIT
    });
    return data.map(issue =>
      singleDoc(
        {
          key: issue.id,
          title: issue.production_task?.task_number || issue.issue_number,
          note: joinNote([
            issue.workshop?.name,
            issue.recipient?.name && `${issue.recipient.name}领`,
            `${issue.line_count} 样`,
            issue.issue_number
          ])
        },
        issue.id
      )
    );
  }
};
