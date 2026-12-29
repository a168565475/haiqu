import type { RouteLocationRaw } from 'vue-router';
import { fetchUnorderedPrinting } from '@/api/cutPiecePrinting';
import { getSewingOverview } from '@/api/sewingOutsourcingWorkbench';
import { fetchTubeOptions } from '@/api/tubeOutsourcing';
import { DOC_LIMIT, joinNote, singleDoc } from '@/components/guide/doc-guide';
import type { DocGuide } from '@/components/guide/doc-guide';
import { guideState } from '@/components/guide/guide-start';
import type { UnorderedCraft } from '@/types/menuTodos';
import type { SewingUnorderedTask } from '@/types/sewingOutsourcingWorkbench';

export const craftNames: Record<UnorderedCraft, string> = { SEWING: '车缝', SCREEN_PRINTING: '丝印' };
/** 喷塑没有“该开还没开”的提醒，但一样能带着开 */
export type CreateCraft = UnorderedCraft | 'POWDER_COATING';
export type CreateTask = Pick<SewingUnorderedTask, 'schedule_product_id'>;
export const createPermissions: Record<CreateCraft, string> = {
  POWDER_COATING: 'outsourcing.add_outsourcingorder',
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
export function createPage(craft: CreateCraft, task: CreateTask, guided = false): RouteLocationRaw {
  const query = { schedule_product_id: task.schedule_product_id };
  const state = guided ? guideState : undefined;
  if (craft === 'SCREEN_PRINTING') return { name: 'cut-piece-printing-new', query, state };
  const category = craft === 'SEWING' ? { category: 'cutting' } : {};
  return { name: 'workshop-outsourcing-tube-new', query: { ...category, ...query }, state };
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

/** 排产要外发喷塑、还没建过单的，新的在前 */
async function loadPowder(search: string) {
  const { tasks } = await fetchTubeOptions(undefined, true);
  const word = search.toLowerCase();
  return tasks
    .map(task => ({ task, names: [...new Set(task.products.map(product => product.product_name))].join('、') }))
    .filter(({ task, names }) => `${task.task_number} ${names}`.toLowerCase().includes(word))
    .sort((one, other) => other.task.task_number.localeCompare(one.task.task_number, 'zh-CN', { numeric: true }))
    .slice(0, DOC_LIMIT)
    .map(({ task, names }) =>
      singleDoc(
        { key: task.id, title: task.task_number, note: joinNote([names, `${task.products.length} 款没开`]) },
        { schedule_product_id: task.products[0]!.schedule_product_id ?? '' }
      )
    );
}

const shared = { question: '给哪张任务单开？点一下就开始。', placeholder: '打任务单号或产品名称' };

/** 开外发单的引导，从该开还没开的任务单里选 */
export const createGuides: Record<CreateCraft, DocGuide<CreateTask>> = {
  POWDER_COATING: {
    ...shared,
    key: 'powder-order',
    title: '教我开喷塑外发单',
    empty: '没有能开的：都开过了，或者还没排产。',
    load: loadPowder
  },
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
