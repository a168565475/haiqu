import type { GuideStep } from '@/hooks/use-step-guide';
import { isTimes, isUnitPrice } from '@/utils/wage-total';
import { fromRow, tableRows } from '@/components/guide/table-rows';
import type { GuideContext } from '@/components/guide/guide-context';
import { isBlank, rowsProblem } from './scheme-rows';
import type { EditorRow } from './scheme-rows';
import type { SchemeEditor } from './use-scheme-editor';

export const schemeTable = '[data-testid="scheme-rows"]';
const byTestId = (id: string) => () => document.querySelector(`.scheme-editor [data-testid="${id}"]`);
const cell = (index: number, id: string) => () =>
  tableRows(schemeTable)[index]?.querySelector(`[data-testid="${id}"]`)?.closest('.el-input');

export const schemePhases = ({ existing }: SchemeEditor) => [...(existing.value ? [] : ['起名字']), '填工序', '保存'];

interface RowView {
  row: EditorRow;
  index: number;
  phase: number;
}

function rowSteps({ priced }: SchemeEditor, { row, index, phase }: RowView, guide: GuideContext): GuideStep[] {
  const name = row.name.trim() || '这道工序';
  const wrongPrice = Boolean(row.price.trim()) && !isUnitPrice(row.price);
  const wrongTimes = !isTimes(row.times);
  const typing = { phase, hold: 'typing', autoFocus: true } as const;
  const steps: GuideStep[] = [
    {
      ...typing,
      key: `name:${row.key}`,
      text: '这道工序叫什么？',
      target: cell(index, 'scheme-row-name'),
      done: Boolean(row.name.trim())
    }
  ];
  if (!priced.value) return steps;
  const unpriced = `unpriced:${row.key}`;
  return [
    ...steps,
    {
      ...typing,
      key: `price:${row.key}`,
      text: wrongPrice ? '单价只能填数字，比如 0.04。' : `「${name}」做一次给多少钱？`,
      tip: '填完按回车。还没定价就点「先不填单价」。',
      target: cell(index, 'scheme-row-price'),
      done: isUnitPrice(row.price) || (!row.price.trim() && guide.settled.has(unpriced)),
      action: { label: '先不填单价', run: () => guide.settle(unpriced) }
    },
    {
      ...typing,
      key: `times:${row.key}`,
      text: wrongTimes ? '次数要填 1 或更大的整数。' : `做一件，「${name}」要做几次？`,
      tip: '做 1 次就直接按回车。总价会自动算好。',
      target: cell(index, 'scheme-row-times'),
      done: !wrongTimes && (guide.settled.has(`times:${row.key}`) || row.times.trim() !== '1' || !row.price.trim()),
      action: wrongTimes ? undefined : { label: `就做 ${row.times} 次`, run: () => guide.settle(`times:${row.key}`) }
    }
  ];
}

export function schemeSteps(editor: SchemeEditor, guide: GuideContext): GuideStep[] {
  const { form, existing, priced } = editor;
  const first = existing.value ? 0 : 1;
  const rows = form.rows.map((row, index) => ({ row, index }));
  const filled = rows.filter(({ row }) => !isBlank(row));
  const last = rows.at(-1);
  const problem = rowsProblem(form.rows, priced.value);
  return [
    ...(existing.value
      ? []
      : [
          {
            key: 'scheme-name',
            phase: 0,
            text: '先给方案起个名字，一般用产品名。',
            tip: '比如「铁管五档椅」。填完按回车。',
            target: () => byTestId('scheme-name')()?.closest('.el-input'),
            done: Boolean(form.name.trim()),
            hold: 'typing',
            autoFocus: true
          } as const
        ]),
    ...fromRow(rows, guide.line)
      .filter(({ row, index }) => !isBlank(row) || (!filled.length && index === 0))
      .flatMap(({ row, index }) => rowSteps(editor, { row, index, phase: first }, guide)),
    {
      key: `more:${filled.length}`,
      phase: first,
      text: '还有工序吗？在空行里接着填。',
      tip: '工序多的话，点「一次加多道」，可以从 Excel 整列粘过来。',
      target: () => (last ? cell(last.index, 'scheme-row-name')() : null),
      done: guide.settled.has('all-rows'),
      action: { label: '都填好了', run: () => guide.settle('all-rows') }
    },
    {
      key: 'save',
      phase: first + 1,
      text: problem ? '还差一点才能保存。' : '核对一下，对了就点「保存」。',
      tip: problem || '以后新建工价选用这个方案，工序和工价会自动带出来。',
      target: byTestId('scheme-save'),
      done: false
    }
  ];
}
