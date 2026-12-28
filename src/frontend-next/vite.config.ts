import process from 'node:process';
import { URL, fileURLToPath } from 'node:url';
import { loadEnv } from 'vite';
import { defineConfig } from 'vitest/config';
import { setupVitePlugins } from './build/plugins';

/** 共用的旧弹窗把标题写死为衬线体；新前端只用一种字体，打包时统一换掉 */
const singleFontFamily = {
  postcssPlugin: 'erp-single-font-family',
  Declaration(node: { prop: string; value: string }) {
    if (node.prop === 'font-family' && node.value.includes('Noto Serif SC')) node.value = 'var(--erp-font-body)';
  }
};

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd());
  const buildTime = new Date().toISOString();
  const target = process.env.VITE_PROXY_TARGET || 'http://127.0.0.1:8000';
  // 本机把旧前端也放在同一个网址的 /old/ 下，和正式站一样；没设就不转
  const legacyTarget = process.env.VITE_LEGACY_PROXY_TARGET;

  return {
    base: env.VITE_BASE_URL,
    resolve: {
      alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) }
    },
    plugins: setupVitePlugins(buildTime),
    css: { postcss: { plugins: [singleFontFamily] } },
    server: {
      host: '0.0.0.0',
      port: 9527,
      // 不改 Host，让 Django 的 CSRF 来源校验看到浏览器真实访问的地址
      proxy: {
        '/api': { target },
        '/media': { target },
        ...(legacyTarget ? { '/old': { target: legacyTarget, ws: true } } : {})
      }
    },
    build: { reportCompressedSize: false },
    test: {
      environment: 'jsdom',
      include: ['src/**/*.spec.ts'],
      server: { deps: { inline: ['element-plus'] } }
    }
  };
});
