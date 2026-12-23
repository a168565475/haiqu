/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** 部署子路径 */
  readonly VITE_BASE_URL: string;
  /** 旧前端地址，未迁移页面跳到这里 */
  readonly VITE_LEGACY_BASE_URL: string;
  readonly VITE_API_BASE_URL: string;
  readonly VITE_APP_TITLE: string;
  readonly VITE_STORAGE_PREFIX: string;
}

interface ImportMeta {
  readonly env: ImportMetaEnv;
}

declare module '*.vue' {
  import type { DefineComponent } from 'vue';
  const component: DefineComponent<object, object, any>;
  export default component;
}
