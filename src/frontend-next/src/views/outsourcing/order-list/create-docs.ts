import type { RouteLocationRaw } from 'vue-router';
import { fetchUnorderedPrinting } from '@/api/cutPiecePrinting';
import { getSewingOverview } from '@/api/sewingOutsourcingWorkbench';
import { DOC_LIMIT, joinNote, singleDoc } from '@/components/guide/doc-guide';
import type { DocGuide } from '@/components/guide/doc-guide';
import { guideState } from '@/components/guide/guide-start';
import type { UnorderedCraft } from '@/types/menuTodos';
import type { SewingUnorderedTask } from '@/types/sewingOutsourcingWorkbench';

export const craftNames: Record<UnorderedCraft, string> = { SEWING: '车缝', SCREEN_PRINTING: '丝印' };
export const createPermissions: Record<UnorderedCraft, string> = {
  SEWING: 'outsourcing.add_outsourcingorder',
  SCREEN_PRINTING: 'outsourcing.manage_cutpieceprinting'
};

export interface UnorderedTasks {
  as_of: string;
  tasks: SewingUnorderedTask[];
}

/** 排产要外发、还没开单的任务；过了计划车缝回货日的算晚 */
export async function loadUnordered(craft: UnorderedCraft): Promise<UnorderedTasks> {
  if (craft === 'SCREEN_PRINTING') return fetchUnorderedPrinting();
  const { as_of, unordered } = await getSewingOverview();
  return { as_of, tasks: unordered?.tasks ?? [] };
}
export const lateTasks = ({ as_of, tasks }: UnorderedTasks) => tasks.filter(task => task.sewing_return_date < as_of);

/** 去给这张任务单开单，任务和产品先带好 */
export function createPage(craft: UnorderedCraft, task: SewingUnorderedTask, guided = false): RouteLocationRaw {
  const query = { schedule_product_id: task.schedule_product_id };
  const state = guided ? guideState : undefined;
  if (craft === 'SCREEN_PRINTING') return { name: 'cut-piece-printing-new', query, state };
  return { name: 'workshop-outsourcing-tube-new', query: { category: 'cutting', ...query }, state };
}

/** 平时只列已经晚了的，和提醒的张数一样；打单号找时没晚的也列 */
async function loadTasks(craft: UnorderedCraft, search: string) {
  const found = await loadUnordered(craft);
  const late = lateTasks(found);
  const word = search.toLowerCase();
  const shown = search
    ? found.tasks.filter(task => `${task.task_number} ${task.products}`.toLowerCase().includes(word))
    : late;
  return (shown.length || search ? shown : found.tasks).slice(0, DOC_LIMIT).map(task =>
    singleDoc(
      {
        key: task.task_id,
        title: task.task_number,
        note: joinNote([task.products, `${task.product_count} 款没开`, `计划 ${task.sewing_return_date} 车缝回货`])
      },
      task
    )
  );
}

const shared = { question: '给哪张任务单开？点一下就开始。', placeholder: '打任务单号或产品名称' };

/** 开外发单的引导，从该开还没开的任务单里选 */
export const createGuides: Record<UnorderedCraft, DocGuide<SewingUnorderedTask>> = {
  SEWING: {
    ...shared,
    key: 'sewing-order',
    title: '教我开车缝外发单',
    empty: '要外发车缝的任务单都开过了。',
    note: '先列已经过了车缝回货日的，别的打单号找。',
    load: search => loadTasks('SEWING', search)
  },
  SCREEN_PRINTING: {
    ...shared,
    key: 'printing-order',
    title: '教我开丝印外发单',
    empty: '要外发丝印的任务单都开过了。',
    note: '先列已经过了车缝回货日的，别的打单号找。',
    load: search => loadTasks('SCREEN_PRINTING', search)
  }
};
