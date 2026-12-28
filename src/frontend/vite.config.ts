import { fileURLToPath, URL } from 'node:url'

import vue from '@vitejs/plugin-vue'
import { defineConfig, type Plugin } from 'vite'
import { createDevelopmentProxy } from './devProxy'

const proxyTransport = createDevelopmentProxy(process.env.VITE_PROXY_TARGET)

// 放在子目录下跑时（本机的 /old/）给页面加上 <base>，路由才知道自己的根在哪。
// 正式站的 /old/index.html 是上线时加的，按根目录构建时这里什么都不做。
function baseTagUnderSubpath(): Plugin {
  let base = '/'
  return {
    name: 'base-tag-under-subpath',
    configResolved(config) {
      base = config.base
    },
    transformIndexHtml: () => (base === '/' ? [] : [{ tag: 'base', attrs: { href: base }, injectTo: 'head-prepend' }]),
  }
}

export default defineConfig({
  build: {
    rollupOptions: {
      input: {
        index: fileURLToPath(new URL('./index.html', import.meta.url)),
        warehouse: fileURLToPath(new URL('./wecom/workbench/warehouse.html', import.meta.url)),
      },
    },
  },
  plugins: [vue(), baseTagUnderSubpath(), {
    name: 'development-proxy-connections',
    configureServer(server) {
      server.middlewares.use((request, _response, next) => {
        if (/^\/wecom\/workbench(?:\/warehouse(?:\/(?:purchase|issue|inbound|dispatch|returns))?|\/[A-Za-z_]+)?\/?(?:\?|$)/.test(request.url ?? '')) {
          request.url = '/wecom/workbench/warehouse.html'
        }
        next()
      })
      server.httpServer?.once('close', () => proxyTransport.agent.destroy())
    },
  }],
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
  server: {
    host: '0.0.0.0',
    port: 5173,
    strictPort: true,
    // Windows 挂载目录需要轮询；排除测试产物，避免文件检查挤占接口代理的 DNS 解析线程。
    watch: {
      usePolling: true,
      interval: 1000,
      binaryInterval: 2000,
      ignored: ['**/.tmp/**', '**/qa/**', '**/outputs/**', '**/logs/**', '**/dist-*/**'],
    },
    allowedHosts: ['.trycloudflare.com'],
    proxy: {
      '^/(mcp/factory(?:/|$)|\\.well-known/oauth-(?:protected-resource|authorization-server)/mcp/factory$|oauth/|\\.well-known/oauth-authorization-server$)': {
        target: proxyTransport.target,
        agent: proxyTransport.agent,
      },
      '/api': {
        target: proxyTransport.target,
        agent: proxyTransport.agent,
      },
      '/media': {
        target: proxyTransport.target,
        agent: proxyTransport.agent,
      },
    },
  },
})
