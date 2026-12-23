import { describe, expect, it } from 'vitest';
import { renderMarkdown } from '../assistantMarkdown';
import { splitSource } from '../assistantSource';

describe('renderMarkdown', () => {
  it('转义网页标签和脚本', () => {
    const html = renderMarkdown('<script>alert(1)</script> **粗** <img src=x onerror=alert(1)>');
    expect(html).not.toContain('<script');
    expect(html).not.toContain('<img');
    expect(html).toContain('&lt;script&gt;');
    expect(html).toContain('<strong>粗</strong>');
  });

  it('显示标题、列表、表格，去掉文档头', () => {
    const html = renderMarkdown(
      '---\nid: X\n---\n# 标题\n\n- 一\n- 二\n\n1. 甲\n\n| 列 | 值 |\n|---|---|\n| a | <b> |\n\n> 引用'
    );
    expect(html).not.toContain('id: X');
    expect(html).toContain('<h2>标题</h2>');
    expect(html).toContain('<ul><li>一</li><li>二</li></ul>');
    expect(html).toContain('<ol><li>甲</li></ol>');
    expect(html).toContain('<th>列</th>');
    expect(html).toContain('<td>&lt;b&gt;</td>');
    expect(html).toContain('<blockquote>引用</blockquote>');
  });
});

describe('splitSource', () => {
  it('拆开网址和文字，只有 http 网址做成链接', () => {
    expect(splitSource('https://www.reimo.com/a ；https://lei.test/x ；知识库《产品》')).toEqual([
      { text: 'reimo.com', url: 'https://www.reimo.com/a' },
      { text: 'lei.test', url: 'https://lei.test/x' },
      { text: '知识库《产品》' }
    ]);
    expect(splitSource('推断依据：https://a.test/p')).toEqual([
      { text: '推断依据：' },
      { text: 'a.test', url: 'https://a.test/p' }
    ]);
    const script = ['javascript', 'alert(1)'].join(':');
    expect(splitSource(script)).toEqual([{ text: script }]);
  });
});
