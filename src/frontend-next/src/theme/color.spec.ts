import { describe, expect, it } from 'vitest';
import { contrast, siderColorVars, themeColorVars } from './color';
import { colorPresets, siderSwatches, themeSwatches } from './settings';

describe('自选主题色', () => {
  it.each(themeSwatches)('%s 的按钮和选中文字在浅色、深色下都看得清', color => {
    for (const dark of [false, true]) {
      const vars = themeColorVars(color, dark);
      expect(contrast(vars['--erp-color-brand']!, '#ffffff')).toBeGreaterThanOrEqual(4.5);
      expect(contrast(vars['--erp-color-selected-text']!, vars['--erp-color-selected']!)).toBeGreaterThanOrEqual(4.5);
    }
  });
});

describe('自选侧边栏颜色', () => {
  // 除了预设，还放几种用户可能随手选的中间色
  it.each([...siderSwatches, '#ffffff', '#10b981', '#f59e0b', '#5b63f2', '#808080'])(
    '%s 配任何主题色，菜单文字和选中项都看得清',
    sider => {
      for (const theme of [...themeSwatches, ...colorPresets.map(preset => preset.themeColor)]) {
        const vars = siderColorVars(sider, theme);
        expect(contrast(vars['--erp-color-text-regular']!, sider)).toBeGreaterThanOrEqual(4.5);
        expect(contrast(vars['--erp-color-text-muted']!, sider)).toBeGreaterThanOrEqual(4.5);
        expect(contrast(vars['--erp-color-selected-text']!, vars['--erp-color-selected']!)).toBeGreaterThanOrEqual(4.5);
        expect(contrast(vars['--erp-logo-color']!, sider)).toBeGreaterThanOrEqual(4.5);
        expect(vars['--erp-color-selected']).not.toBe(vars['--erp-color-surface']);
      }
    }
  );
});
