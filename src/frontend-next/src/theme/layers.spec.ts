import { readFileSync, readdirSync } from 'node:fs';
import { resolve } from 'node:path';
import process from 'node:process';
import { describe, expect, it } from 'vitest';
import { layers } from './layers';

const src = resolve(process.cwd(), 'src');
const read = (file: string) => readFileSync(resolve(src, file), 'utf8');

describe('最上面几层的高低', () => {
  it('顺序对，离 Element Plus 自己的计数远，层与层之间也拉开', () => {
    const { guideRing, chat, guide, confirm } = layers;
    expect(guideRing).toBeLessThan(chat);
    // 聊天窗、气泡、确认框里还会再弹下拉，各自往上加一，不能追上更高的一层
    expect(guide - chat).toBeGreaterThanOrEqual(1_000_000);
    expect(confirm - guide).toBeGreaterThanOrEqual(1_000_000);
    expect(Math.min(...Object.values(layers))).toBeGreaterThan(900_000);
  });

  it('样式里的数字和这里一致', () => {
    const tokens = read('styles/css/tokens.css');
    const value = (name: string) => Number(tokens.match(new RegExp(`--erp-layer-${name}: (\\d+);`))?.[1]);
    expect(value('guide-ring')).toBe(layers.guideRing);
    expect(value('chat')).toBe(layers.chat);
    expect(value('guide')).toBe(layers.guide);
    expect(value('confirm')).toBe(layers.confirm);
  });

  it('要浮在弹窗上面的地方都用这几层，不各写各的数字', () => {
    const files = readdirSync(src, { recursive: true, encoding: 'utf8' }).filter(
      file => /\.(?:vue|ts|scss)$/.test(file) && !file.endsWith('.spec.ts')
    );
    const fixed = files.filter(file => /z-index: *[3-9]\d{3}\b|zIndex: *[3-9]\d{3}\b/.test(read(file)));
    expect(fixed).toEqual([]);
  });
});
