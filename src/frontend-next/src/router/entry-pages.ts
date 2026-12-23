import type { RouteLocationNormalized } from 'vue-router';
import { directReceiptTitle, internalReceiptTitle } from '@/utils/internalReceipt';
import type { useAuthStore } from '@/stores/auth';
import { canOpenPage, hasWorkshopOnlyPlanAccess } from './pageAccess';

type AuthStore = ReturnType<typeof useAuthStore>;

const workshopPermissions = [
  'production_scheduling.view_productionschedule',
  'workshop_reporting.view_workreport',
  'inventory.view_finishedgoodsreceipt'
];

/** 登录后按岗位进入哪个工作台，规则与旧前端一致；返回空表示停在通用首页 */
export function workbenchFor(auth: AuthStore) {
  const roles = new Set(auth.user?.effective_access?.roles.map(role => role.code));
  const superuser = Boolean(auth.user?.is_superuser);

  if (roles.has('WAREHOUSE_KEEPER')) return 'warehouse-workbench';
  if (auth.isWorkshopDirector && canOpenPage('workshop-workbench', auth)) return 'workshop-workbench';
  if (!superuser && roles.has('OUTSOURCING') && canOpenPage('sewing-outsourcing-workbench', auth)) {
    return 'sewing-outsourcing-workbench';
  }
  if (!superuser && canOpenPage('merchandiser-workbench', auth)) return 'merchandiser-workbench';
  if (auth.hasPermission('production_tasks.view_productiontask')) return 'production-overview';
  if (superuser || auth.hasAnyPermission(workshopPermissions)) return 'workshop-workbench';
  if (auth.hasPermission('procurement.view_purchaseorder')) return 'purchase-workbench';
  return '';
}

/** 车间只看计划的人没有仓库页权限，仓库的入库记录换成车间自己的记录页 */
function workshopRecordsFor(name: RouteLocationNormalized['name'], auth: AuthStore) {
  if (!hasWorkshopOnlyPlanAccess(auth) || auth.hasPermission('inventory.receive_material')) return '';
  let target = '';
  if (name === 'semi-receipt-records') target = 'workshop-semi-receipt-records';
  if (name === 'finished-goods-inventory' || name === 'finished-goods-inbound-records') {
    target = 'workshop-finished-receipt-records';
  }
  return target && canOpenPage(target, auth) ? target : '';
}

/** 旧收发链接换到现在的记录页 */
export function movedPage(to: RouteLocationNormalized, auth: AuthStore) {
  const { tab, ...query } = to.query;
  if (to.name === 'finished-goods-inventory' && (tab === 'records' || tab === 'outbounds')) {
    const name = tab === 'records' ? 'finished-goods-inbound-records' : 'finished-goods-outbounds';
    return { name, query, replace: true };
  }
  const records = workshopRecordsFor(to.name, auth);
  return records ? { name: records, query: to.query, replace: true } : undefined;
}

/** 半成品入库两条路由按车间类别显示标题和菜单位置 */
export function applyReceiptTitle(to: RouteLocationNormalized) {
  const category = to.query.plan_category;
  if (to.name === 'direct-semi-receipt') {
    const title = directReceiptTitle(category);
    to.meta.headerTitle = `仓库管理 / 车间入库 / ${title}`;
    to.meta.breadcrumbs = [
      { label: '仓库管理' },
      { label: '车间入库', to: '/inventory/semi-finished/receipts' },
      { label: title }
    ];
  }
  if (to.name !== 'internal-semi-receipt') return;
  to.meta.activeMenu = category === 'METAL' ? 'workshop-internal-plan' : 'material-inventory';
  if (category === 'CUTTING' || category === 'SEWING') {
    const title = internalReceiptTitle(category);
    to.meta.headerTitle = `生产车间 / 作业计划 / ${title}`;
    to.meta.breadcrumbs = [
      { label: '生产车间' },
      { label: '作业计划', to: `/workshop/plans/${category.toLowerCase()}` },
      { label: title }
    ];
  }
}
