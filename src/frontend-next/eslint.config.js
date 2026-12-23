import { readFileSync } from 'node:fs';
import { defineConfig } from '@soybeanjs/eslint-config';

// 与旧前端逐字节一致的共用文件，由 pnpm check:erp 保证同步，不在这里改格式
const shared = JSON.parse(readFileSync(new URL('./scripts/erp-shared.json', import.meta.url), 'utf8'));

export default defineConfig(
  { vue: true, unocss: true },
  {
    rules: {
      'vue/multi-word-component-names': ['warn', { ignores: ['index', 'App'] }],
      'vue/component-name-in-template-casing': ['warn', 'PascalCase', { registeredComponentsOnly: false }],
      'unocss/order-attributify': 'off'
    }
  },
  {
    // 用例里逐步操作页面本来就要按顺序等待
    files: ['**/*.spec.ts'],
    rules: {
      'no-await-in-loop': 'off',
      'max-params': 'off',
      '@typescript-eslint/no-use-before-define': 'off'
    }
  },
  {
    ignores: [...shared.files, 'src/router/legacy-routes.ts']
  }
);
