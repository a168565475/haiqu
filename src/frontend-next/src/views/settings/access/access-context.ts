import { inject, provide } from 'vue';
import type { InjectionKey } from 'vue';
import type { AccessPage } from './use-access-page';

const accessPageKey: InjectionKey<AccessPage> = Symbol('access-page');

export const provideAccessPage = (page: AccessPage) => provide(accessPageKey, page);

/** 权限页的内容块都操作同一份资料，直接取本页状态，不逐层传参数 */
export function useAccessContext(): AccessPage {
  const page = inject(accessPageKey);
  if (!page) throw new Error('权限页的内容块只能放在权限管理或员工页里使用');
  return page;
}
