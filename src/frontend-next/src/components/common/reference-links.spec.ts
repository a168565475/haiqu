import { describe, expect, it } from 'vitest';
import { renderMarkdown } from '@/views/outreach/assistantMarkdown';
import { markReferences, placeReferences } from './reference-links';

function render(source: string, links: Record<string, string>) {
  const marked = markReferences(source, links);
  return placeReferences(renderMarkdown(marked.text), marked.references);
}

describe('单号链接', () => {
  it('把见过的单号变成站内链接，长单号优先', () => {
    const html = render('**HT26001-2** 和 ht26001、HT260011', { HT26001: '/a', 'HT26001-2': '/b' });
    expect(html).toContain('<strong><a data-reference href="/b">HT26001-2</a></strong>');
    expect(html).toContain('<a data-reference href="/a">ht26001</a>');
    expect(html).toContain('HT260011');
    expect(html.match(/<a /g)).toHaveLength(2);
  });

  it('没见过的分单不会被截成半个链接', () => {
    expect(render('HT26001-3', { HT26001: '/a' })).not.toContain('<a');
  });

  it('只认站内地址，正文里的标签仍然转义', () => {
    const html = render('A100 B200 <img src=x onerror=alert(1)>', { A100: 'data:text/html,x', B200: '//evil.test' });
    expect(html).not.toContain('<a');
    expect(html).not.toContain('<img');
    expect(render('C300', { C300: '/x?a="><script>' })).toContain('href="/x?a=&quot;&gt;&lt;script&gt;"');
  });
});
