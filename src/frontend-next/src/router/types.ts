import type { RouteMeta } from 'vue-router';

/** 旧前端的命名页面，由 pnpm sync:erp 生成 */
export interface LegacyRoute {
  path: string;
  name: string;
  meta: Pick<RouteMeta, 'layout' | 'headerTitle' | 'breadcrumbs'>;
}
