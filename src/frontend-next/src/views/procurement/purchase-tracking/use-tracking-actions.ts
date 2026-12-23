import { ref } from 'vue';
import { useRouter } from 'vue-router';
import type { PurchaseTrackingAction, PurchaseTrackingRow } from '@/types/purchaseTracking';

/** 操作入口由后端给出，只允许跳到系统内真实存在的页面 */
export function useTrackingActions() {
  const router = useRouter();
  const actionError = ref('');

  function localAction({ path }: PurchaseTrackingAction): boolean {
    // eslint-disable-next-line no-control-regex -- 控制字符和反斜杠可能被浏览器当成外部地址
    if (!path.startsWith('/') || path.startsWith('//') || /[\\\u0000-\u001F]/.test(path) || /%5c/i.test(path)) {
      return false;
    }
    const target = router.resolve(path);
    return (
      target.matched.length > 0 &&
      target.name !== 'not-found' &&
      !target.matched.some(record => record.path.includes(':pathMatch'))
    );
  }

  /** 同类操作有多个来源时收进一个下拉 */
  function actionGroups(row: PurchaseTrackingRow): PurchaseTrackingAction[][] {
    const groups = new Map<string, PurchaseTrackingAction[]>();
    row.actions.filter(localAction).forEach(action => {
      groups.set(action.kind, [...(groups.get(action.kind) ?? []), action]);
    });
    return [...groups.values()];
  }

  async function openAction(action: PurchaseTrackingAction) {
    if (!localAction(action)) return;
    actionError.value = '';
    try {
      await router.push(action.path);
    } catch {
      actionError.value = '无法打开采购入口，请重试。';
    }
  }

  return { actionError, actionGroups, openAction };
}
