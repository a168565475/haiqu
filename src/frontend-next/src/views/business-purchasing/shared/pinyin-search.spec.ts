import { describe, expect, it } from 'vitest';
import { searchByPinyin } from './pinyin-search';

const rows = [
  { name: '甲地胜纯厂', short: '胜纯', pinyin: 'jdscc jiadishengchunchang sc shengchun' },
  { name: '乙地硕择厂（丝）', short: '硕择', pinyin: 'ydszcss yidishuozechang sz shuoze' },
  { name: '丙地叁森厂', short: '叁森', pinyin: 'bdssc bingdisansenchang ss sansen' }
];
const found = (text: string) => searchByPinyin(rows, text, row => [row.name, row.short]).map(row => row.short);

describe('拼音搜索', () => {
  it('首字母、全拼、汉字都行，简称对上的排前面', () => {
    expect(found('ss')).toEqual(['叁森', '硕择']);
    expect(found('SANSEN')).toEqual(['叁森']);
    expect(found('胜')).toEqual(['胜纯']);
    expect(found('没有')).toEqual([]);
    expect(found(' ')).toHaveLength(3);
  });
});
