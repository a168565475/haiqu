import type { RouteLocationNormalized } from 'vue-router';

const legacyBase = import.meta.env.VITE_LEGACY_BASE_URL;

/** 同一路径在旧前端的完整地址 */
export function legacyUrl(fullPath: string) {
  return `${legacyBase}${fullPath.replace(/^\/+/, '')}`;
}

/** 首次打开时替换历史记录，避免按返回键又被带回旧前端 */
export function openLegacyPage(to: RouteLocationNormalized, from: RouteLocationNormalized) {
  const url = legacyUrl(to.fullPath);
  if (from.matched.length) window.location.assign(url);
  else window.location.replace(url);
}
