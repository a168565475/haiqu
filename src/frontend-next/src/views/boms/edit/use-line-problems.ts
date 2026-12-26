import { computed, ref } from 'vue';
import type { BomLineInput, BomSectionInput } from '@/types/bom';
import type { BomDocument } from './use-bom-document';
import type { LineErrorState } from './use-line-errors';
import type { LineValidation } from './use-line-validation';
import type { MissingSpecification } from './missing-specification';

/** 一行还差什么；从后端返回的行可能找不到位置 */
export interface LineProblem {
  sectionIndex: number;
  lineIndex: number;
  place: string;
  message: string;
}

const nameOf = (line: BomLineInput) => String(line.part_name ?? '').trim() || '还没选品名';

/** 哪几行还没填完：存草稿时原样留着，确认前一次列全，点一下跳过去 */
export function useLineProblems(parts: {
  document: BomDocument;
  validation: LineValidation;
  specification: MissingSpecification;
  errors: LineErrorState;
}) {
  const { bom, sections, activeSectionIndex, selectedLineIndex, showSection } = parts.document;
  const { lineFieldError, draftFieldError } = parts.validation;
  const problems = ref<LineProblem[]>([]);
  const problemsOpen = ref(false);
  /** 弹窗标题；空着就是“还有几处要补” */
  const problemsTitle = ref('');
  /** 表格要滚动到的行 */
  const revealedLineIndex = ref(-1);

  /** 存草稿时部位可以还没有裁片，确认时不行 */
  function lineProblem(section: BomSectionInput, line: BomLineInput, complete: boolean) {
    if (!String(line.part_name ?? '').trim()) return '还没选品名';
    const missing = parts.specification.missingSpecification(section.title, line);
    if (missing) return `还缺${missing}`;
    const index = section.lines.indexOf(line);
    const message = (complete ? lineFieldError : draftFieldError)(section, line, index);
    return message.replace(`“${section.title}”第 ${index + 1} 行`, '').replace(/^的/, '');
  }

  function problemAt(section: BomSectionInput, line: BomLineInput, message: string): LineProblem {
    const lineIndex = section.lines.indexOf(line);
    return {
      sectionIndex: sections.value.indexOf(section),
      lineIndex,
      place: `${section.title}第 ${lineIndex + 1} 行「${nameOf(line)}」`,
      message
    };
  }

  function findProblems(complete: boolean) {
    return sections.value.flatMap(section =>
      section.lines.flatMap(line => {
        const message = lineProblem(section, line, complete);
        return message ? [problemAt(section, line, message)] : [];
      })
    );
  }

  function reveal({ sectionIndex, lineIndex }: Pick<LineProblem, 'sectionIndex' | 'lineIndex'>) {
    if (!sections.value[sectionIndex]?.lines[lineIndex]) return;
    showSection(sectionIndex);
    selectedLineIndex.value = lineIndex;
    revealedLineIndex.value = lineIndex;
  }

  function showProblems(found: LineProblem[], title = '') {
    parts.errors.showLineErrors();
    problems.value = found;
    problemsTitle.value = title;
    problemsOpen.value = true;
    const first = found.find(item => item.lineIndex >= 0);
    if (first) reveal(first);
  }

  function openProblem(problem: LineProblem) {
    problemsOpen.value = false;
    reveal(problem);
  }

  /** 后端逐行返回的原因，例如“五金件第 3 行「铆钉」：按公斤买，还缺单个材料重量（kg）” */
  function parseServerProblem(text: string): LineProblem {
    const match = /^(.+?)第 (\d+) 行「.*?」：/.exec(text);
    const sectionIndex = match ? sections.value.findIndex(section => section.title === match[1]) : -1;
    if (!match || sectionIndex < 0) return { sectionIndex: -1, lineIndex: -1, place: '', message: text };
    return {
      sectionIndex,
      lineIndex: Number(match[2]) - 1,
      place: match[0].slice(0, -1),
      message: text.slice(match[0].length)
    };
  }

  /** 已确认的旧单不追着要补；新加的行和这次改过的行照常算 */
  const counts = (line: BomLineInput) => bom.value?.status !== 'VERIFIED' || !line.id || parts.errors.isTouched(line);
  const missingLines = computed(() =>
    sections.value.map(section =>
      section.lines.filter(line => counts(line) && Boolean(lineProblem(section, line, true)))
    )
  );
  /** 每个分区还差几处：同一行缺几格就算几处 */
  const missingCounts = computed(() =>
    missingLines.value.map((lines, index) =>
      lines.reduce((total, line) => total + Math.max(1, parts.errors.countErrors(sections.value[index]!, line)), 0)
    )
  );
  const isMissing = (line: BomLineInput) => missingLines.value.some(lines => lines.includes(line));

  /** 跳到这个分区下一处没填的行，到底了再从头来 */
  function revealMissing(sectionIndex: number) {
    const section = sections.value[sectionIndex];
    const indexes = (missingLines.value[sectionIndex] ?? []).map(line => section!.lines.indexOf(line));
    if (!indexes.length) return;
    const current = activeSectionIndex.value === sectionIndex ? selectedLineIndex.value : -1;
    parts.errors.showLineErrors();
    reveal({ sectionIndex, lineIndex: indexes.find(index => index > current) ?? indexes[0]! });
  }

  return {
    problems,
    problemsOpen,
    problemsTitle,
    revealedLineIndex,
    lineProblem,
    problemAt,
    findProblems,
    showProblems,
    showServerProblems: (texts: string[], title = '') => showProblems(texts.map(parseServerProblem), title),
    openProblem,
    reveal,
    missingCounts,
    isMissing,
    revealMissing
  };
}

export type LineProblems = ReturnType<typeof useLineProblems>;
