import type { PluginOption } from 'vite';
import vue from '@vitejs/plugin-vue';
import unocss from '@unocss/vite';
import Components from 'unplugin-vue-components/vite';
import { ElementPlusResolver } from 'unplugin-vue-components/resolvers';
import { setupHtmlPlugin } from './html';

export function setupVitePlugins(buildTime: string): PluginOption[] {
  return [
    vue(),
    unocss(),
    // 只自动引入 Element Plus 组件；样式在 src/plugins/assets.ts 整包引入，本项目组件一律显式 import
    Components({ dts: false, dirs: [], resolvers: [ElementPlusResolver({ importStyle: false })] }),
    setupHtmlPlugin(buildTime)
  ];
}
