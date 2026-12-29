/** 标红、加大的字，存法和后端 emphasis.py 一样：[[红大:文字]]、[[红:文字]]、[[大:文字]] */
export interface Run {
  text: string;
  red: boolean;
  big: boolean;
}
export type Emphasis = 'red' | 'big';

const MARK = /\[\[(红大|红|大):([\s\S]*?)\]\]/g;
/** 旧合同里这一项的名称几乎都是红的 */
export const RED_LABELS = new Set(['单个净重']);

export function readRuns(source: string): Run[] {
  const runs: Run[] = [];
  let end = 0;
  for (const match of source.matchAll(MARK)) {
    runs.push({ text: source.slice(end, match.index), red: false, big: false });
    runs.push({ text: match[2], red: match[1].includes('红'), big: match[1].includes('大') });
    end = match.index + match[0].length;
  }
  runs.push({ text: source.slice(end), red: false, big: false });
  return runs.filter(run => run.text);
}

export function writeRuns(runs: Run[]): string {
  const merged: Run[] = [];
  runs.forEach(run => {
    const last = merged[merged.length - 1];
    if (last && last.red === run.red && last.big === run.big) last.text += run.text;
    else if (run.text) merged.push({ ...run });
  });
  return merged
    .map(({ text, red, big }) => {
      // 连着两个方括号是记号，正文里只留一个
      const safe = text.replace(/\[\[/g, '[').replace(/\]\]/g, ']');
      const kind = `${red ? '红' : ''}${big ? '大' : ''}`;
      return kind ? `[[${kind}:${safe}]]` : safe;
    })
    .join('');
}

export const plainText = (source: string) =>
  readRuns(source)
    .map(run => run.text)
    .join('');

const chars = (source: string) => readRuns(source).flatMap(run => run.text.split('').map(text => ({ ...run, text })));

/** 选中的字是不是全都标了 */
export const hasEmphasis = (source: string, [start, end]: [number, number], kind: Emphasis) => {
  const picked = chars(source).slice(start, end);
  return picked.length > 0 && picked.every(char => char[kind]);
};

export function toggleEmphasis(source: string, [start, end]: [number, number], kind: Emphasis): string {
  const on = !hasEmphasis(source, [start, end], kind);
  return writeRuns(
    chars(source).map((char, index) => (index >= start && index < end ? { ...char, [kind]: on } : char))
  );
}

/** 条款里要填的空，比如 [[红大:{交期}]]：前后的文字，和填进去的字是什么样 */
export function splitAt(body: string, variable: string) {
  const at = body.indexOf(variable);
  if (!variable || at < 0) return { found: false, before: '', token: '', after: body, red: false, big: false };
  const marked = [...body.matchAll(MARK)].find(match => match[2] === variable);
  const token = marked ? marked[0] : variable;
  const start = marked ? marked.index : at;
  return {
    found: true,
    before: body.slice(0, start),
    token,
    after: body.slice(start + token.length),
    red: marked?.[1].includes('红') ?? false,
    big: marked?.[1].includes('大') ?? false
  };
}
