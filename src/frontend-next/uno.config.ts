import { defineConfig } from '@unocss/vite';
import transformerDirectives from '@unocss/transformer-directives';
import transformerVariantGroup from '@unocss/transformer-variant-group';
import presetWind3 from '@unocss/preset-wind3';
import type { Theme } from '@unocss/preset-wind3';
import { presetSoybeanAdmin } from '@sa/uno-preset';

// 颜色只引用 src/styles/css/tokens.css 里的变量，浅色和深色共用一套类名
export default defineConfig<Theme>({
  content: { pipeline: { exclude: ['node_modules', 'dist'] } },
  theme: {
    colors: {
      primary: 'var(--erp-color-brand)',
      danger: 'var(--erp-color-danger)',
      warning: 'var(--erp-color-warning)',
      success: 'var(--erp-color-success)',
      page: 'var(--erp-color-page)',
      surface: 'var(--erp-color-surface)',
      line: 'var(--erp-color-border)',
      ink: 'var(--erp-color-text-primary)',
      secondary: 'var(--erp-color-text-secondary)',
      hovered: 'var(--erp-color-hover)'
    }
  },
  transformers: [transformerDirectives(), transformerVariantGroup()],
  presets: [presetWind3({ dark: 'class' }), presetSoybeanAdmin()]
});
