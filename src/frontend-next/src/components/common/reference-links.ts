/** 把正文里的单号换成站内链接。先放占位符再排版，排版后换回来，正文其他内容仍然全部转义。 */
export interface Reference {
  text: string;
  path: string;
}

const OPEN = '\uE000';
const CLOSE = '\uE001';

function escapeHtml(text: string) {
  return text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
}

/** 只认站内地址，挡住 //other.site 和 javascript: */
export function isInternalPath(path: string) {
  return /^\/(?![/\\])/.test(path);
}

export function markReferences(source: string, links: Record<string, string>) {
  const references: Reference[] = [];
  const text = source.replaceAll(OPEN, '').replaceAll(CLOSE, '');
  const numbers = Object.keys(links)
    .filter(number => number && isInternalPath(links[number]))
    .sort((a, b) => b.length - a.length);
  if (!numbers.length) return { text, references };
  const pattern = numbers.map(number => number.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|');
  const paths = new Map(numbers.map(number => [number.toUpperCase(), links[number]]));
  // HT26001 后面还跟着 -2 时是另一张单，不能只把前半截变成链接
  const matcher = new RegExp(`(?<![A-Za-z0-9])(?:${pattern})(?![A-Za-z0-9]|-\\d)`, 'gi');
  return {
    text: text.replace(matcher, found => {
      references.push({ text: found, path: paths.get(found.toUpperCase())! });
      return `${OPEN}${references.length - 1}${CLOSE}`;
    }),
    references
  };
}

export function placeReferences(html: string, references: Reference[]) {
  return html.replace(new RegExp(`${OPEN}(\\d+)${CLOSE}`, 'g'), (_, index: string) => {
    const { text, path } = references[Number(index)];
    return `<a data-reference href="${escapeHtml(path)}">${escapeHtml(text)}</a>`;
  });
}
