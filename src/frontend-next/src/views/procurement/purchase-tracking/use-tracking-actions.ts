import { ref } from 'vue';
import { useRouter } from 'vue-router';
import type { PurchaseTrackingAction, PurchaseTrackingRow } from '@/types/purchaseTracking';

const PURCHASE_KINDS: PurchaseTrackingAction['kind'][] = ['view_order', 'view_group', 'create_group', 'create_batch'];

/** 看单、下单都在同一页：生产任务单的采购单页面。包材有自己的采购页，下单入口照后端给的走 */
function purchaseAction(row: PurchaseTrackingRow, action: PurchaseTrackingAction): PurchaseTrackingAction {
  if (!PURCHASE_KINDS.includes(action.kind)) return action;
  if (row.purchase_scope !== 'PACKAGING') {
    return { kind: 'view_order', label: '去采购', path: `/purchase-orders/tasks/${row.production_task_id}` };
  }
  if (action.kind !== 'view_order' || !row.purchase_group_id) return action;
  return { ...action, label: '去采购', path: `/packaging-purchases/${row.purchase_group_id}` };
}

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

  /** 去同一个地方的只留一个；同类操作有多个去处时收进一个下拉 */
  function actionGroups(row: PurchaseTrackingRow): PurchaseTrackingAction[][] {
    const groups = new Map<string, PurchaseTrackingAction[]>();
    const actions = row.actions.filter(localAction).map(action => purchaseAction(row, action));
    actions.forEach((action, index) => {
      if (actions.findIndex(item => item.path === action.path) !== index) return;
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
